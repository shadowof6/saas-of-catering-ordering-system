"""活动分组管理（T4-01）：商家店长专用，操作留痕。

规则（需求 §4.1.8）：
- 新增 / 编辑 / 启用禁用 / 删除；
- 分组下存在坐席时禁止删除；
- 分组仅针对活动区（堂食坐席无分组）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.activity_group import ActivityGroup
from app.models.seat import Seat
from app.schemas.shop import GroupCreateRequest, GroupOut, GroupUpdateRequest
from app.services.operation_log import record_operation
from app.services.renumber_service import renumber_by_sort

router = APIRouter(dependencies=[Depends(owner_only)])


@router.get("")
async def list_groups(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    groups = (
        await db.execute(
            select(ActivityGroup)
            .where(ActivityGroup.tenant_id == ctx.tenant_id)
            .order_by(ActivityGroup.seq, ActivityGroup.id)
        )
    ).scalars().all()
    # 附带每组坐席明细（数量 + 名称），便于后台展示
    seats = (
        await db.execute(
            select(Seat)
            .where(Seat.tenant_id == ctx.tenant_id, Seat.group_id.isnot(None))
            .order_by(Seat.seq)
        )
    ).scalars().all()
    counts, seats_by_group = {}, {}
    for seat in seats:
        counts[seat.group_id] = counts.get(seat.group_id, 0) + 1
        seats_by_group.setdefault(seat.group_id, []).append(seat)
    return ok(data=[
        {
            "id": g.id, "seq": g.seq, "name": g.name, "sort": g.sort, "status": g.status,
            "seat_count": counts.get(g.id, 0),
            "seats": [
                {"id": st.id, "seq": st.seq, "name": st.name, "is_enabled": st.is_enabled}
                for st in seats_by_group.get(g.id, [])
            ],
        }
        for g in groups
    ])


@router.post("")
async def create_group(
    body: GroupCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    group = ActivityGroup(tenant_id=ctx.tenant_id, seq=None, name=body.name, sort=body.sort)
    db.add(group)
    await db.flush()
    await renumber_by_sort(db, ActivityGroup, ctx.tenant_id)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="activity_group.create", target_type="activity_group", target_id=group.id,
        detail={"name": group.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": group.id, "seq": group.seq, "name": group.name}, message="创建成功")


@router.patch("/{group_id}")
async def update_group(
    group_id: int,
    body: GroupUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    group = (
        await db.execute(
            select(ActivityGroup).where(
                ActivityGroup.id == group_id, ActivityGroup.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if group is None:
        raise BizError(code="GROUP_NOT_FOUND", message="分组不存在", http_status=404)

    changes = {}
    if body.name is not None and body.name != group.name:
        changes["name"] = {"from": group.name, "to": body.name}
        group.name = body.name
    if body.sort is not None and body.sort != group.sort:
        changes["sort"] = {"from": group.sort, "to": body.sort}
        group.sort = body.sort
    if body.status is not None and body.status != group.status:
        changes["status"] = {"from": group.status, "to": body.status}
        group.status = body.status
    await db.commit()
    if "sort" in changes:
        await renumber_by_sort(db, ActivityGroup, ctx.tenant_id)
        await db.commit()

    if changes:
        await record_operation(
            db, ctx=ctx, action="activity_group.update", target_type="activity_group", target_id=group.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    return ok(message="已保存")


@router.delete("/{group_id}")
async def delete_group(
    group_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    group = (
        await db.execute(
            select(ActivityGroup).where(
                ActivityGroup.id == group_id, ActivityGroup.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if group is None:
        raise BizError(code="GROUP_NOT_FOUND", message="分组不存在", http_status=404)

    # 分组下存在坐席时禁止删除（需求 §4.1.8）
    seat_count = len(
        (
            await db.execute(
                select(Seat.id).where(Seat.group_id == group.id, Seat.tenant_id == ctx.tenant_id)
            )
        ).all()
    )
    if seat_count > 0:
        raise BizError(
            code="GROUP_HAS_SEATS",
            message=f"该分组下有 {seat_count} 个活动区坐席，请先迁移坐席后再删除",
        )

    await db.delete(group)
    await db.commit()
    await renumber_by_sort(db, ActivityGroup, ctx.tenant_id)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="activity_group.delete", target_type="activity_group", target_id=group_id,
        detail={"name": group.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已删除")
