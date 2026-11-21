"""会员管理（T3-02）/ 会员等级 / 储值套餐 / 期初积分迁移（T3-04）：商家店长专用。"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.member import Member
from app.models.member_ext import InitialPoints, MemberLevel, PointsFlow, RechargePackage
from app.services.operation_log import record_operation
from app.services.seq_service import next_seq
from app.services.points_service import (
    SCENE_MANUAL_DEDUCT,
    SCENE_MANUAL_GRANT,
    import_initial_points,
    record_points,
)

router = APIRouter(dependencies=[Depends(owner_only)])


# ---------- 会员列表 ----------

@router.get("/members")
async def list_members(
    keyword: str = "",
    page: int = 1,
    page_size: int = 20,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """会员列表：昵称/手机号、余额、积分、注册时间（需求 §4.1.6）。"""
    query = select(Member).where(Member.tenant_id == ctx.tenant_id)
    if keyword:
        like = f"%{keyword}%"
        query = query.where(or_(Member.nickname.like(like), Member.phone.like(like)))
    total = len((await db.execute(query.with_only_columns(Member.id))).all())
    members = (
        await db.execute(
            query.order_by(Member.seq).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()
    return ok(data={
        "total": total,
        "items": [
            {
                "id": m.id,
                "seq": m.seq or 0,
                "nickname": m.nickname,
                "phone": m.phone,
                "balance": m.balance_principal + m.balance_bonus,
                "balance_principal": m.balance_principal,
                "balance_bonus": m.balance_bonus,
                "points": m.points,
                "level_id": m.level_id,
                "register_time": m.register_time.isoformat() if m.register_time else None,
            }
            for m in members
        ],
    })


# ---------- 手动积分调整（100% 人工，红线） ----------

class PointsAdjustRequest(BaseModel):
    delta: int = Field(description="正数发放 / 负数扣减")
    remark: str = Field(min_length=1, max_length=256, description="备注必填（操作留痕）")


@router.post("/members/{member_id}/points-adjust")
async def adjust_points(
    member_id: int,
    body: PointsAdjustRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    member = (
        await db.execute(
            select(Member).where(Member.id == member_id, Member.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise BizError(code="MEMBER_NOT_FOUND", message="会员不存在", http_status=404)

    scene = SCENE_MANUAL_GRANT if body.delta > 0 else SCENE_MANUAL_DEDUCT
    balance = await record_points(
        db, member=member, delta=body.delta, scene=scene,
        remark=body.remark, operator_id=ctx.user_id,
    )
    await record_operation(
        db, ctx=ctx, action="member.points_adjust", target_type="member", target_id=member.id,
        detail={"delta": body.delta, "balance_after": balance, "remark": body.remark},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"points": balance}, message="积分已调整")


class PointsBatchAdjustRequest(BaseModel):
    member_ids: List[int] = Field(min_length=1, max_length=500)
    delta: int = Field(description="正数发放 / 负数扣减")
    remark: str = Field(min_length=1, max_length=256)


@router.post("/members/points-batch-adjust")
async def batch_adjust_points(
    body: PointsBatchAdjustRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """批量手动发放/扣减积分（§4.1.7：支持单条/批量），逐会员写流水，部分失败返回明细。"""
    done, failed = [], []
    for mid in body.member_ids:
        member = (
            await db.execute(
                select(Member).where(Member.id == mid, Member.tenant_id == ctx.tenant_id)
            )
        ).scalar_one_or_none()
        if member is None:
            failed.append({"member_id": mid, "reason": "会员不存在"})
            continue
        if body.delta < 0 and member.points + body.delta < 0:
            failed.append({"member_id": mid, "reason": f"积分不足（当前 {member.points}）"})
            continue
        scene = SCENE_MANUAL_GRANT if body.delta > 0 else SCENE_MANUAL_DEDUCT
        await record_points(
            db, member=member, delta=body.delta, scene=scene,
            remark=body.remark, operator_id=ctx.user_id,
        )
        done.append(mid)
    await record_operation(
        db, ctx=ctx, action="member.points_batch_adjust", target_type="member",
        detail={"delta": body.delta, "done": done, "failed": failed, "remark": body.remark},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"done": done, "failed": failed}, message=f"批量调整完成：成功 {len(done)} 人，失败 {len(failed)} 人")


# ---------- 会员等级 ----------

class LevelCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    sort: int = 0


@router.get("/member-levels")
async def list_levels(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    levels = (
        await db.execute(
            select(MemberLevel).where(MemberLevel.tenant_id == ctx.tenant_id).order_by(MemberLevel.seq)
        )
    ).scalars().all()
    return ok(data=[{"id": l.id, "seq": l.seq or 0, "name": l.name, "sort": l.sort} for l in levels])


@router.post("/member-levels")
async def create_level(
    body: LevelCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.services.seq_service import next_seq
    level = MemberLevel(
        tenant_id=ctx.tenant_id, name=body.name, sort=body.sort,
        seq=await next_seq(db, MemberLevel, ctx.tenant_id),
    )
    db.add(level)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="member_level.create", target_type="member_level", target_id=level.id,
        detail={"name": level.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": level.id, "seq": level.seq, "name": level.name}, message="创建成功")


class MemberLevelAssignRequest(BaseModel):
    level_id: Optional[int] = None


@router.post("/members/{member_id}/level")
async def assign_level(
    member_id: int,
    body: MemberLevelAssignRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    member = (
        await db.execute(
            select(Member).where(Member.id == member_id, Member.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise BizError(code="MEMBER_NOT_FOUND", message="会员不存在", http_status=404)
    if body.level_id is not None:
        await _check_level(db, ctx.tenant_id, body.level_id)
    member.level_id = body.level_id
    await db.commit()
    return ok(message="已设置")


async def _check_level(db: AsyncSession, tenant_id: int, level_id: int) -> None:
    exists = (
        await db.execute(
            select(MemberLevel.id).where(
                MemberLevel.id == level_id, MemberLevel.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if exists is None:
        raise BizError(code="LEVEL_NOT_FOUND", message="会员等级不存在")


# ---------- 储值套餐 ----------

class PackageCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    price: int = Field(gt=0, description="实付金额（分）")
    bonus: int = Field(default=0, ge=0, description="赠送金额（分）")
    is_enabled: bool = True


@router.get("/recharge-packages")
async def list_packages(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    packages = (
        await db.execute(
            select(RechargePackage)
            .where(RechargePackage.tenant_id == ctx.tenant_id)
            .order_by(RechargePackage.seq)
        )
    ).scalars().all()
    return ok(data=[
        {"id": p.id, "seq": p.seq or 0, "name": p.name, "price": p.price, "bonus": p.bonus, "is_enabled": p.is_enabled}
        for p in packages
    ])


@router.post("/recharge-packages")
async def create_package(
    body: PackageCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump()
    payload["seq"] = await next_seq(db, RechargePackage, ctx.tenant_id)
    package = RechargePackage(tenant_id=ctx.tenant_id, **payload)
    db.add(package)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="recharge_package.create", target_type="recharge_package", target_id=package.id,
        detail={"name": package.name, "price": package.price, "bonus": package.bonus},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": package.id, "seq": package.seq}, message="创建成功")


@router.patch("/recharge-packages/{package_id}")
async def update_package(
    package_id: int,
    body: PackageCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    package = (
        await db.execute(
            select(RechargePackage).where(
                RechargePackage.id == package_id, RechargePackage.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if package is None:
        raise BizError(code="PACKAGE_NOT_FOUND", message="套餐不存在", http_status=404)
    for field, value in body.model_dump().items():
        setattr(package, field, value)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="recharge_package.update", target_type="recharge_package", target_id=package.id,
        detail=body.model_dump(), client_ip=request.client.host if request.client else "",
    )
    return ok(message="已保存")


# ---------- 期初积分迁移（T3-04） ----------

class InitialPointsRow(BaseModel):
    phone: str
    points: int
    remark: str = ""


class InitialPointsImportRequest(BaseModel):
    rows: List[InitialPointsRow] = Field(min_length=1, max_length=1000)


@router.post("/initial-points/import")
async def import_points(
    body: InitialPointsImportRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """批量/单条录入期初积分（手机号唯一；未注册暂存，注册绑定后自动认领）。"""
    result = await import_initial_points(
        db, tenant_id=ctx.tenant_id, rows=[r.model_dump() for r in body.rows]
    )
    await record_operation(
        db, ctx=ctx, action="initial_points.import", target_type="initial_points",
        detail=result, client_ip=request.client.host if request.client else "",
    )
    return ok(data=result)


@router.get("/initial-points")
async def list_initial_points(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(InitialPoints)
            .where(InitialPoints.tenant_id == ctx.tenant_id)
            .order_by(InitialPoints.id.desc())
            .limit(200)
        )
    ).scalars().all()
    return ok(data=[
        {
            "id": r.id, "seq": r.seq or 0, "phone": r.phone, "points": r.points,
            "claimed_status": r.claimed_status, "claimed_member_id": r.claimed_member_id,
            "remark": r.remark,
        }
        for r in rows
    ])
