"""商家后台活动配置接口（T4-03 券类型 / T4-04 券模板 / T4-06 活动券 / T4-08 活动发布）。"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.activity import Coupon, CouponTemplate, CouponType, StoreActivity
from app.services.operation_log import record_operation
from app.services.seq_service import next_seq

router = APIRouter(dependencies=[Depends(owner_only)])


# ---------- 券类型（T4-03） ----------

class CouponTypeCreateRequest(BaseModel):
    type_name: str = Field(min_length=1, max_length=64)
    remark: str = Field(default="", max_length=256)


class CouponTypeUpdateRequest(BaseModel):
    """券类型更新：全字段可选（支持仅停用/启用）。"""

    type_name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    remark: Optional[str] = Field(default=None, max_length=256)
    status: Optional[str] = Field(default=None, pattern="^(enabled|disabled)$")


@router.get("/coupon-types")
async def list_coupon_types(
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db)
) -> dict:
    types = (
        await db.execute(
            select(CouponType).where(CouponType.tenant_id == ctx.tenant_id).order_by(CouponType.seq)
        )
    ).scalars().all()
    # 模板引用计数（引用中的类型禁删）
    counts = dict(
        (
            await db.execute(
                select(CouponTemplate.coupon_type_id, func.count(CouponTemplate.id))
                .where(CouponTemplate.tenant_id == ctx.tenant_id)
                .group_by(CouponTemplate.coupon_type_id)
            )
        ).all()
    )
    return ok(data=[
        {"id": t.id, "seq": t.seq or 0, "type_name": t.type_name, "remark": t.remark, "status": t.status,
         "template_count": counts.get(t.id, 0)}
        for t in types
    ])


@router.post("/coupon-types")
async def create_coupon_type(
    body: CouponTypeCreateRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump()
    payload["seq"] = await next_seq(db, CouponType, ctx.tenant_id)
    coupon_type = CouponType(tenant_id=ctx.tenant_id, **payload)
    db.add(coupon_type)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_type.create", target_type="coupon_type", target_id=coupon_type.id,
        detail=body.model_dump(), client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": coupon_type.id, "seq": coupon_type.seq}, message="创建成功")


@router.patch("/coupon-types/{type_id}")
async def update_coupon_type(
    type_id: int, body: CouponTypeUpdateRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    coupon_type = await _get_type(db, ctx.tenant_id, type_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(coupon_type, field, value)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_type.update", target_type="coupon_type", target_id=type_id,
        detail=body.model_dump(), client_ip=request.client.host if request.client else "",
    )
    return ok(message="已保存")


@router.delete("/coupon-types/{type_id}")
async def delete_coupon_type(
    type_id: int, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    """被券模板引用时禁止删除（需求 §4.1.2）。"""
    coupon_type = await _get_type(db, ctx.tenant_id, type_id)
    ref_count = len(
        (
            await db.execute(
                select(CouponTemplate.id).where(
                    CouponTemplate.coupon_type_id == type_id,
                    CouponTemplate.tenant_id == ctx.tenant_id,
                )
            )
        ).all()
    )
    if ref_count:
        raise BizError(code="TYPE_IN_USE", message=f"该券类型被 {ref_count} 个券模板引用，请先解除引用")
    await db.delete(coupon_type)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_type.delete", target_type="coupon_type", target_id=type_id,
        detail={"name": coupon_type.type_name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已删除")


async def _get_type(db: AsyncSession, tenant_id: int, type_id: int) -> CouponType:
    coupon_type = (
        await db.execute(
            select(CouponType).where(CouponType.id == type_id, CouponType.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if coupon_type is None:
        raise BizError(code="TYPE_NOT_FOUND", message="券类型不存在", http_status=404)
    return coupon_type


# ---------- 券模板（T4-04） ----------

class CouponTemplateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    coupon_type_id: int = Field(description="所属券类型（必选，生成的券继承）")
    validity_type: str = Field(pattern="^(fixed|after_days)$")
    fixed_start: Optional[datetime] = None
    fixed_end: Optional[datetime] = None
    after_days: Optional[int] = Field(default=None, ge=1, le=3650)
    use_rule: str = Field(default="", max_length=256)
    stack_rule: str = Field(default="", max_length=256)
    status: str = Field(default="enabled", pattern="^(enabled|disabled)$")

    @model_validator(mode="after")
    def check_validity(self):
        if self.validity_type == "fixed" and not (self.fixed_start and self.fixed_end):
            raise ValueError("固定时间类型必须提供生效与失效时间")
        if self.validity_type == "after_days" and not self.after_days:
            raise ValueError("必须提供领取后有效天数")
        return self


@router.get("/coupon-templates")
async def list_templates(
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db)
) -> dict:
    templates = (
        await db.execute(
            select(CouponTemplate).where(CouponTemplate.tenant_id == ctx.tenant_id).order_by(CouponTemplate.seq)
        )
    ).scalars().all()
    types = {
        t.id: t.type_name
        for t in (
            await db.execute(select(CouponType).where(CouponType.tenant_id == ctx.tenant_id))
        ).scalars().all()
    }
    return ok(data=[
        {
            "id": t.id, "seq": t.seq or 0, "name": t.name, "coupon_type_id": t.coupon_type_id,
            "coupon_type_name": types.get(t.coupon_type_id, "?"),
            "validity_type": t.validity_type, "after_days": t.after_days,
            "fixed_start": t.fixed_start.isoformat() if t.fixed_start else None,
            "fixed_end": t.fixed_end.isoformat() if t.fixed_end else None,
            "use_rule": t.use_rule, "stack_rule": t.stack_rule, "status": t.status,
        }
        for t in templates
    ])


@router.post("/coupon-templates")
async def create_template(
    body: CouponTemplateRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    await _get_type(db, ctx.tenant_id, body.coupon_type_id)  # 必须归属本店券类型
    payload = body.model_dump()
    payload["seq"] = await next_seq(db, CouponTemplate, ctx.tenant_id)
    template = CouponTemplate(tenant_id=ctx.tenant_id, **payload)
    db.add(template)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_template.create", target_type="coupon_template", target_id=template.id,
        detail={"name": template.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": template.id, "seq": template.seq}, message="创建成功")


@router.patch("/coupon-templates/{template_id}")
async def update_template(
    template_id: int, body: CouponTemplateRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    template = (
        await db.execute(
            select(CouponTemplate).where(
                CouponTemplate.id == template_id, CouponTemplate.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if template is None:
        raise BizError(code="TEMPLATE_NOT_FOUND", message="券模板不存在", http_status=404)
    await _get_type(db, ctx.tenant_id, body.coupon_type_id)
    for field, value in body.model_dump().items():
        setattr(template, field, value)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_template.update", target_type="coupon_template", target_id=template_id,
        detail={"name": template.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已保存")


@router.patch("/coupon-templates/{template_id}/status")
async def update_template_status(
    template_id: int,
    body: CouponTypeUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """券模板启停（需求 §4.1.3：支持券模板启停）。"""
    template = (
        await db.execute(
            select(CouponTemplate).where(
                CouponTemplate.id == template_id, CouponTemplate.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if template is None:
        raise BizError(code="TEMPLATE_NOT_FOUND", message="券模板不存在", http_status=404)
    if body.status is not None:
        template.status = body.status
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_template.status", target_type="coupon_template", target_id=template.id,
        detail={"status": template.status}, client_ip=request.client.host if request.client else "",
    )
    return ok(message=f"模板已{'启用' if template.status == 'enabled' else '停用'}（停用后不再发券，历史券不受影响）")


@router.delete("/coupon-templates/{template_id}")
async def delete_template(
    template_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除券模板（解除券类型引用的途径）：已被券引用时禁止删除。"""
    template = (
        await db.execute(
            select(CouponTemplate).where(
                CouponTemplate.id == template_id, CouponTemplate.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if template is None:
        raise BizError(code="TEMPLATE_NOT_FOUND", message="券模板不存在", http_status=404)

    used = len(
        (
            await db.execute(
                select(Coupon.id).where(
                    Coupon.template_id == template_id, Coupon.tenant_id == ctx.tenant_id
                )
            )
        ).all()
    )
    if used:
        raise BizError(
            code="TEMPLATE_IN_USE",
            message=f"该模板已发出 {used} 张券，无法删除；可将其停用（停用后不再发券）",
        )
    await db.delete(template)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon_template.delete", target_type="coupon_template", target_id=template_id,
        detail={"name": template.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已删除（解除其对券类型的引用）")


# 活动券管理（T4-06）

@router.get("/coupons")
async def list_coupons(
    coupon_no: str = "", phone: str = "", coupon_type_id: int = 0, status: str = "",
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    """券列表：按手机号/券号/券类型/状态筛选（需求 §4.1.4）。"""
    from app.models.member import Member

    query = select(Coupon).where(Coupon.tenant_id == ctx.tenant_id)
    if coupon_no:
        query = query.where(Coupon.coupon_no.like(f"%{coupon_no}%"))
    if coupon_type_id:
        query = query.where(Coupon.coupon_type_id == coupon_type_id)
    if status:
        query = query.where(Coupon.status == status)
    if phone:
        query = query.join(Member, Member.id == Coupon.member_id).where(Member.phone.like(f"%{phone}%"))
    coupons = (await db.execute(query.order_by(Coupon.id.desc()).limit(200))).scalars().all()

    member_ids = {c.member_id for c in coupons}
    members = {
        m.id: m
        for m in (
            await db.execute(select(Member).where(Member.id.in_(member_ids or {0})))
        ).scalars().all()
    }
    types = {
        t.id: t.type_name
        for t in (
            await db.execute(select(CouponType).where(CouponType.tenant_id == ctx.tenant_id))
        ).scalars().all()
    }
    return ok(data=[
        {
            "id": c.id, "coupon_no": c.coupon_no,
            "member": members.get(c.member_id).nickname if members.get(c.member_id) else c.member_id,
            "phone": members.get(c.member_id).phone if members.get(c.member_id) else "",
            "coupon_type": types.get(c.coupon_type_id, c.coupon_type_id),
            "source": c.source,
            "status": c.status,
            "receive_time": c.receive_time.isoformat() if c.receive_time else None,
            "expire_time": c.expire_time.isoformat() if c.expire_time else None,
            "points_granted": c.points_granted,
            "points_amount": c.points_amount,
        }
        for c in coupons
    ])


class VoidCouponRequest(BaseModel):
    coupon_id: int


@router.post("/coupons/void")
async def void_coupon(
    body: VoidCouponRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    """未使用券手动作废（已核销/已过期不可作废）。"""
    coupon = (
        await db.execute(
            select(Coupon).where(Coupon.id == body.coupon_id, Coupon.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if coupon is None:
        raise BizError(code="COUPON_NOT_FOUND", message="券不存在", http_status=404)
    if coupon.status != "unused":
        raise BizError(code="COUPON_STATUS_ERROR", message="仅未使用状态的券可作废")
    coupon.status = "voided"
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="coupon.void", target_type="coupon", target_id=coupon.id,
        detail={"coupon_no": coupon.coupon_no}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已作废")


# ---------- 门店活动发布（T4-08，仅展示用） ----------

class ActivityRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    rule_desc: str = Field(default="", max_length=2000)
    is_published: bool = True


@router.get("/activities")
async def list_activities(
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db)
) -> dict:
    acts = (
        await db.execute(
            select(StoreActivity).where(StoreActivity.tenant_id == ctx.tenant_id).order_by(StoreActivity.seq)
        )
    ).scalars().all()
    return ok(data=[
        {
            "id": a.id, "seq": a.seq or 0, "name": a.name,
            "start_time": a.start_time.isoformat() if a.start_time else None,
            "end_time": a.end_time.isoformat() if a.end_time else None,
            "rule_desc": a.rule_desc, "is_published": a.is_published,
        }
        for a in acts
    ])


@router.post("/activities")
async def create_activity(
    body: ActivityRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump()
    payload["seq"] = await next_seq(db, StoreActivity, ctx.tenant_id)
    activity = StoreActivity(tenant_id=ctx.tenant_id, **payload)
    db.add(activity)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="activity.create", target_type="store_activity", target_id=activity.id,
        detail={"name": activity.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": activity.id, "seq": activity.seq}, message="创建成功")


@router.patch("/activities/{activity_id}")
async def update_activity(
    activity_id: int, body: ActivityRequest, request: Request,
    ctx: TenantContext = Depends(owner_only), db: AsyncSession = Depends(get_db),
) -> dict:
    activity = (
        await db.execute(
            select(StoreActivity).where(
                StoreActivity.id == activity_id, StoreActivity.tenant_id == ctx.tenant_id
            )
        )
    ).scalar_one_or_none()
    if activity is None:
        raise BizError(code="ACTIVITY_NOT_FOUND", message="活动不存在", http_status=404)
    for field, value in body.model_dump().items():
        setattr(activity, field, value)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="activity.update", target_type="store_activity", target_id=activity_id,
        detail={"name": activity.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已保存")
