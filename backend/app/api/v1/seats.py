"""坐席管理（T2-03 堂食 / T4-01 活动区）。

需求 §4.1.8：
- 分组仅针对活动区，堂食坐席无分组（group_id=NULL）；
- 活动区坐席新建必须归属指定分组；支持二维码生成 / 打印 / 重置 / 批量迁移分组；
- 堂食坐席仅用于点餐，无签到能力（签到校验按 group_id 判断，T4-02）。

二维码内容统一为 {SEAT_QR_URL_BASE}?c={token}，前端渲染图片。
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.config import settings
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.activity_group import ActivityGroup
from app.models.seat import Seat, gen_seat_token
from app.schemas.shop import (
    BatchMoveSeatsRequest,
    SeatCreateRequest,
    SeatOut,
    SeatUpdateRequest,
)
from app.services.operation_log import record_operation
from app.services.seq_service import next_seq

router = APIRouter(dependencies=[Depends(owner_only)])


def seat_qr_url(seat: Seat) -> str:
    base = settings.SEAT_QR_URL_BASE.rstrip("/")
    return f"{base}?c={seat.token}"


def seat_out(seat: Seat) -> dict:
    data = SeatOut.model_validate(seat).model_dump()
    data["seq"] = seat.seq
    data["kind"] = seat.kind
    data["qr_url"] = seat_qr_url(seat)
    data["is_activity"] = seat.group_id is not None
    return data


async def _get_group(db: AsyncSession, tenant_id: int, group_id: int) -> ActivityGroup:
    group = (
        await db.execute(
            select(ActivityGroup).where(
                ActivityGroup.id == group_id, ActivityGroup.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if group is None:
        raise BizError(code="GROUP_NOT_FOUND", message="活动分组不存在")
    return group


async def _get_seat(db: AsyncSession, tenant_id: int, seat_id: int) -> Seat:
    seat = (
        await db.execute(select(Seat).where(Seat.id == seat_id, Seat.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if seat is None:
        raise BizError(code="SEAT_NOT_FOUND", message="坐席不存在", http_status=404)
    return seat


@router.get("")
async def list_seats(
    type: str = "dining",  # dining=堂食坐席（无分组）/ activity=活动区坐席
    group_id: int = 0,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    query = select(Seat).where(Seat.tenant_id == ctx.tenant_id)
    if type == "activity":
        query = query.where(Seat.group_id.isnot(None))
        if group_id:
            query = query.where(Seat.group_id == group_id)
    else:
        query = query.where(Seat.group_id.is_(None))
    seats = (await db.execute(query.order_by(Seat.id))).scalars().all()
    return ok(data=[seat_out(s) for s in seats])


@router.post("")
async def create_seat(
    body: SeatCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """活动区坐席必须归属已启用分组；不传 group_id 即堂食坐席。"""
    if body.group_id is not None:
        group = await _get_group(db, ctx.tenant_id, body.group_id)
        if group.status != "enabled":
            raise BizError(code="GROUP_DISABLED", message="该分组已停用，无法新建坐席")

    # 堂食/活动区编号各自独立（都从 1 起）
    kind = "activity" if body.group_id is not None else "dining"
    seat = Seat(
        tenant_id=ctx.tenant_id, name=body.name, group_id=body.group_id, kind=kind,
        seq=await next_seq(db, Seat, ctx.tenant_id, kind=kind),
    )
    db.add(seat)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="seat.create", target_type="seat", target_id=seat.id,
        detail={"name": seat.name, "group_id": seat.group_id, "is_activity": seat.group_id is not None},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data=seat_out(seat), message="创建成功")


@router.patch("/{seat_id}")
async def update_seat(
    seat_id: int,
    body: SeatUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    seat = await _get_seat(db, ctx.tenant_id, seat_id)

    changes = {}
    if body.name is not None and body.name != seat.name:
        changes["name"] = {"from": seat.name, "to": body.name}
        seat.name = body.name
    if body.is_enabled is not None and body.is_enabled != seat.is_enabled:
        changes["is_enabled"] = {"from": seat.is_enabled, "to": body.is_enabled}
        seat.is_enabled = body.is_enabled
    if body.group_id is not None and body.group_id != seat.group_id:
        if seat.group_id is None:
            raise BizError(code="DINING_SEAT_NO_GROUP", message="堂食坐席无分组，不可迁移")
        await _get_group(db, ctx.tenant_id, body.group_id)
        changes["group_id"] = {"from": seat.group_id, "to": body.group_id}
        seat.group_id = body.group_id
    await db.commit()

    if changes:
        await record_operation(
            db, ctx=ctx, action="seat.update", target_type="seat", target_id=seat.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    return ok(data=seat_out(seat))


@router.post("/batch-move")
async def batch_move_seats(
    body: BatchMoveSeatsRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """活动区坐席批量迁移分组（T4-01）：堂食坐席跳过并计入 skipped。"""
    group = await _get_group(db, ctx.tenant_id, body.target_group_id)
    moved, skipped = [], []
    for seat_id in body.seat_ids:
        seat = (
            await db.execute(
                select(Seat).where(Seat.id == seat_id, Seat.tenant_id == ctx.tenant_id)
            )
        ).scalar_one_or_none()
        if seat is None or seat.group_id is None or seat.group_id == group.id:
            skipped.append(seat_id)
            continue
        seat.group_id = group.id
        moved.append(seat_id)
    await db.commit()

    if moved:
        await record_operation(
            db, ctx=ctx, action="seat.batch_move", target_type="seat",
            detail={"moved": moved, "to_group": group.name},
            client_ip=request.client.host if request.client else "",
        )
    return ok(data={"moved": moved, "skipped": skipped}, message=f"已迁移 {len(moved)} 个坐席")


@router.post("/{seat_id}/reset-token")
async def reset_seat_token(
    seat_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """重置坐席二维码：旧码立即失效，需重新打印张贴（堂食/活动区通用）。"""
    seat = await _get_seat(db, ctx.tenant_id, seat_id)
    seat.token = gen_seat_token()
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="seat.reset_token", target_type="seat", target_id=seat.id,
        detail={"name": seat.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data=seat_out(seat), message="二维码已重置，请重新打印张贴")
