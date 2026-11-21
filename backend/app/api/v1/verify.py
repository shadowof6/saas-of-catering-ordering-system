"""商家核销小程序接口（阶段四：T4-02 签到查看 / T4-03 选类型 / T4-06 核销 / 积分发放）。

权限：服务员（merchant_staff）+ 店长（owner）均可；严格租户隔离。
注意：核销小程序不受门店活动总开关限制（需求 §4.3）。
"""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_or_staff
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.activity import CheckInRecord, Coupon, CouponType, StoreActivity
from app.models.activity_group import ActivityGroup
from app.services.coupon_service import (
    gen_coupon_no,
    get_verify_session,
    grant_points_for_coupon,
    issue_coupon,
    load_template,
    redeem_coupon,
    set_verify_session,
)
from app.services.operation_log import record_operation

router = APIRouter(dependencies=[Depends(owner_or_staff)])


# ---------- 核销券类型选择（前置操作，T5-02） ----------

@router.get("/coupon-types")
async def enabled_coupon_types(
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """读取商家后台已启用的券类型列表（核销端下拉）。"""
    types = (
        await db.execute(
            select(CouponType).where(
                CouponType.tenant_id == ctx.tenant_id, CouponType.status == "enabled"
            ).order_by(CouponType.id)
        )
    ).scalars().all()
    current = await get_verify_session(ctx.user_id)
    return ok(data={
        "types": [{"id": t.id, "type_name": t.type_name} for t in types],
        "current_type_id": current,
    })


class SelectTypeRequest(BaseModel):
    coupon_type_id: int


@router.post("/session")
async def select_type(
    body: SelectTypeRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """选定本次核销券类型：实时更新校验基准（Redis 会话）。"""
    coupon_type = (
        await db.execute(
            select(CouponType).where(
                CouponType.id == body.coupon_type_id,
                CouponType.tenant_id == ctx.tenant_id,
                CouponType.status == "enabled",
            )
        )
    ).scalar_one_or_none()
    if coupon_type is None:
        raise BizError(code="TYPE_INVALID", message="券类型无效或已停用")

    await set_verify_session(ctx.user_id, ctx.tenant_id, coupon_type.id)
    await record_operation(
        db, ctx=ctx, action="verify.select_type", target_type="coupon_type", target_id=coupon_type.id,
        detail={"type_name": coupon_type.type_name},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"current_type_id": coupon_type.id, "type_name": coupon_type.type_name})


# ---------- 分组签到查看（T5-03） ----------

@router.get("/checkins")
async def checkins(
    group_id: int = 0,
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """按分组查看签到记录（默认全部），适配多主持人多现场。"""
    from sqlalchemy import func

    from app.models.member import Member

    query = (
        select(CheckInRecord, Member.nickname)
        .join(Member, Member.id == CheckInRecord.member_id)
        .where(CheckInRecord.tenant_id == ctx.tenant_id)
        .order_by(CheckInRecord.check_in_time.desc())
        .limit(100)
    )
    if group_id:
        query = query.where(CheckInRecord.group_id == group_id)
    rows = (await db.execute(query)).all()
    groups = (
        await db.execute(
            select(ActivityGroup).where(ActivityGroup.tenant_id == ctx.tenant_id).order_by(ActivityGroup.sort)
        )
    ).scalars().all()
    group_names = {g.id: g.name for g in groups}
    return ok(data={
        "groups": [{"id": g.id, "name": g.name} for g in groups],
        "items": [
            {
                "member": nickname,
                "group_name": group_names.get(r.group_id, r.group_id),
                "check_in_time": r.check_in_time.isoformat(),
            }
            for r, nickname in rows
        ],
    })


# ---------- 核销（T5-04 三层校验） ----------

class RedeemRequest(BaseModel):
    coupon_no: str = Field(min_length=1, max_length=32)


@router.post("/redeem")
async def redeem(
    body: RedeemRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """扫码 / 手动输券号核销：三层校验通过 → 弹出积分录入；券类型不符直接拦截。"""
    coupon = await redeem_coupon(db, tenant_id=ctx.tenant_id, staff_id=ctx.user_id, coupon_no=body.coupon_no)
    await record_operation(
        db, ctx=ctx, action="verify.redeem", target_type="coupon", target_id=coupon.id,
        detail={
            "coupon_no": coupon.coupon_no,
            "verify_coupon_type_id": coupon.verify_coupon_type_id,
            "group_id": coupon.verify_group_id,
        },
        client_ip=request.client.host if request.client else "",
    )
    # 核销后「待商家发放积分」——不自动发
    return ok(data={
        "coupon_id": coupon.id,
        "coupon_no": coupon.coupon_no,
        "points_granted": coupon.points_granted,
        "message": "核销成功，待商家发放积分",
    })


class GrantPointsRequest(BaseModel):
    coupon_id: int
    points: int = Field(gt=0)
    remark: str = Field(default="", max_length=256)


@router.post("/grant-points")
async def grant_points(
    body: GrantPointsRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """人工发放积分（支持延后补发；不可重复发放）。"""
    coupon = await grant_points_for_coupon(
        db, tenant_id=ctx.tenant_id, operator_id=ctx.user_id,
        coupon_id=body.coupon_id, points=body.points, remark=body.remark,
    )
    await record_operation(
        db, ctx=ctx, action="verify.grant_points", target_type="coupon", target_id=coupon.id,
        detail={"coupon_no": coupon.coupon_no, "points": body.points, "remark": body.remark},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"points": coupon.points_amount}, message="积分已发放")


# ---------- 核销与积分记录（T5-06） ----------

@router.get("/records")
async def verify_records(
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    coupons = (
        await db.execute(
            select(Coupon)
            .where(Coupon.tenant_id == ctx.tenant_id, Coupon.status == "used")
            .order_by(Coupon.used_time.desc())
            .limit(200)
        )
    ).scalars().all()
    type_names = {
        t.id: t.type_name
        for t in (
            await db.execute(select(CouponType).where(CouponType.tenant_id == ctx.tenant_id))
        ).scalars().all()
    }
    return ok(data=[
        {
            "coupon_no": c.coupon_no,
            "coupon_type": type_names.get(c.coupon_type_id, c.coupon_type_id),
            "used_time": c.used_time.isoformat() if c.used_time else None,
            "verify_coupon_type": type_names.get(c.verify_coupon_type_id, c.verify_coupon_type_id),
            "points_granted": c.points_granted,
            "points_amount": c.points_amount,
        }
        for c in coupons
    ])


# ---------- 查顾客券（按手机号，T4-06 核销场景） ----------

@router.get("/search-coupons")
async def search_member_coupons(
    phone: str = "",
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """店员按手机号查顾客的未使用活动券（顾客出示手机号即可核销，不必抄券号）。"""
    from app.models.member import Member

    if not phone.strip():
        raise BizError(code="PHONE_REQUIRED", message="请输入顾客手机号")

    member = (
        await db.execute(
            select(Member)
            .where(Member.phone == phone.strip(), Member.tenant_id == ctx.tenant_id)
            .order_by(Member.id.desc())
            .limit(1)
        )
    ).scalars().first()
    if member is None:
        return ok(data={"member": None, "coupons": []})

    coupons = (
        await db.execute(
            select(Coupon).where(
                Coupon.member_id == member.id,
                Coupon.tenant_id == ctx.tenant_id,
                Coupon.status == "unused",
            ).order_by(Coupon.expire_time)
        )
    ).scalars().all()
    type_ids = {c.coupon_type_id for c in coupons}
    type_names = {
        t.id: t.type_name
        for t in (
            await db.execute(
                select(CouponType).where(CouponType.tenant_id == ctx.tenant_id, CouponType.id.in_(type_ids or {0}))
            )
        ).scalars().all()
    }
    return ok(data={
        "member": {"id": member.id, "nickname": member.nickname, "points": member.points},
        "coupons": [
            {
                "id": c.id,
                "coupon_no": c.coupon_no,
                "coupon_type": type_names.get(c.coupon_type_id, c.coupon_type_id),
                "coupon_type_id": c.coupon_type_id,
                "expire_time": c.expire_time.isoformat() if c.expire_time else None,
            }
            for c in coupons
        ],
    })


# ---------- 手动补发券（T4-06，核销端 + 后台通用） ----------

class ReissueRequest(BaseModel):
    member_id: int
    template_id: int


@router.post("/reissue")
async def reissue_coupon(
    body: ReissueRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """手动补发券（过期券无自动补发，仅此通道重新赠券）。"""
    template = await load_template(db, ctx.tenant_id, body.template_id)
    from app.models.member import Member

    member = (
        await db.execute(
            select(Member).where(Member.id == body.member_id, Member.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise BizError(code="MEMBER_NOT_FOUND", message="会员不存在", http_status=404)

    coupon = await issue_coupon(
        db, tenant_id=ctx.tenant_id, template=template, member=member, source="manual"
    )
    await record_operation(
        db, ctx=ctx, action="coupon.reissue", target_type="coupon", target_id=coupon.id,
        detail={"coupon_no": coupon.coupon_no, "member_id": member.id, "template": template.name},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"coupon_no": coupon.coupon_no}, message="补发成功")

@router.get("/records/export")
async def export_verify_records(
    ctx: TenantContext = Depends(owner_or_staff),
    db: AsyncSession = Depends(get_db),
):
    """核销与积分记录导出 CSV（T5-06）。"""
    import csv

    from fastapi.responses import StreamingResponse

    coupons = (
        await db.execute(
            select(Coupon)
            .where(Coupon.tenant_id == ctx.tenant_id, Coupon.status == "used")
            .order_by(Coupon.used_time.desc())
        )
    ).scalars().all()
    type_names = {
        t.id: t.type_name
        for t in (
            await db.execute(select(CouponType).where(CouponType.tenant_id == ctx.tenant_id))
        ).scalars().all()
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["券号", "券类型", "核销时间", "核销时选定类型", "积分发放状态", "积分数量"])
    for c in coupons:
        writer.writerow([
            c.coupon_no,
            type_names.get(c.coupon_type_id, c.coupon_type_id),
            c.used_time.isoformat() if c.used_time else "",
            type_names.get(c.verify_coupon_type_id, c.verify_coupon_type_id),
            "已发放" if c.points_granted else "待发放",
            c.points_amount,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter(["\ufeff" + buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=verify_records.csv"},
    )
