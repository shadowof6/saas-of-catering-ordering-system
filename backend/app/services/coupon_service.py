"""券服务（阶段四）：发券 / 签到 / 核销三层校验 / 人工积分发放。

需求 §2 / §4.3.4 / §11 核心规则：
- 核销前置：服务员在核销端选定本次允许核销的券类型（会话存 Redis）；
- 三层校验：①券有效（未核销/未过期/未作废+租户归属）②会员 1 小时内有效签到
  ③券类型 = 核销端选定类型（不符直接拦截，禁止核销）；核销不限制分组；
- 核销后系统不自动发积分，人工发放（可延后补发）；
- 过期券彻底失效，无自动补发；消费赠券在订单完成时触发。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.core.redis import get_redis
from app.models.activity import CheckInRecord, Coupon, CouponTemplate, CouponType
from app.models.member import Member
from app.models.seat import Seat
from app.services.points_service import SCENE_MANUAL_GRANT, record_points

CHECKIN_VALIDITY = timedelta(hours=1)
_SESSION_KEY = "verify:session:{staff_id}"
_COUPON_NO_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去易混淆字符，动态券码防伪造

# Redis 不可用时的内存兜底（仅单进程开发/测试场景；生产依赖 Redis）
_mem_sessions: dict = {}


def gen_coupon_no() -> str:
    return "".join(secrets.choice(_COUPON_NO_ALPHABET) for _ in range(12))


# ---------- 会话（核销前置：必须先选券类型） ----------

async def set_verify_session(staff_id: int, tenant_id: int, coupon_type_id: int) -> None:
    value = f"{tenant_id}:{coupon_type_id}"
    try:
        await get_redis().setex(_SESSION_KEY.format(staff_id=staff_id), 12 * 3600, value)
    except Exception:  # noqa: BLE001 Redis 不可用 -> 内存兜底
        _mem_sessions[staff_id] = value


async def get_verify_session(staff_id: int) -> Optional[int]:
    """返回当前选定的券类型 ID；未选定为 None（核销入口应置灰）。"""
    value = None
    try:
        value = await get_redis().get(_SESSION_KEY.format(staff_id=staff_id))
    except Exception:  # noqa: BLE001
        value = None
    if not value:
        value = _mem_sessions.get(staff_id)
    if not value:
        return None
    return int(value.split(":")[1])


# ---------- 签到（T4-02） ----------

async def check_in(db: AsyncSession, *, member: Member, seat: Seat) -> CheckInRecord:
    """活动区扫码签到：覆盖旧签到记录，刷新 1 小时有效期与所属分组。"""
    if seat.group_id is None:
        raise BizError(code="NOT_ACTIVITY_SEAT", message="堂食坐席无签到能力")  # 语义上不会发生（调用方过滤）

    # 覆盖式：删除该会员旧签到（保留唯一最新记录，满足「自动覆盖刷新」）
    old = (
        await db.execute(select(CheckInRecord).where(CheckInRecord.member_id == member.id))
    ).scalars().all()
    for record in old:
        await db.delete(record)

    record = CheckInRecord(
        tenant_id=member.tenant_id,
        member_id=member.id,
        seat_id=seat.id,
        group_id=seat.group_id,
        check_in_time=datetime.now(),
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def latest_checkin(db: AsyncSession, member_id: int) -> Optional[CheckInRecord]:
    """最新一条签到记录；超过 1 小时视为无效（返回 None）。"""
    record = (
        await db.execute(
            select(CheckInRecord).where(CheckInRecord.member_id == member_id)
        )
    ).scalar_one_or_none()
    if record is None:
        return None
    if datetime.now() - record.check_in_time > CHECKIN_VALIDITY:
        return None
    return record


# ---------- 发券（T4-05 消费赠券 / T4-06 手动补发） ----------

async def issue_coupon(
    db: AsyncSession, *, tenant_id: int, template: CouponTemplate,
    member: Member, source: str, order_id: Optional[int] = None,
) -> Coupon:
    """按模板生成一张券：券类型继承模板；有效期按模板规则计算；过期后彻底失效。"""
    now = datetime.now()
    if template.validity_type == "fixed":
        expire = template.fixed_end
    else:
        expire = now + timedelta(days=template.after_days or 0)

    coupon = Coupon(
        tenant_id=tenant_id,
        coupon_no=gen_coupon_no(),
        template_id=template.id,
        coupon_type_id=template.coupon_type_id,
        member_id=member.id,
        source=source,
        source_order_id=order_id,
        receive_time=now,
        expire_time=expire,
    )
    db.add(coupon)
    await db.flush()
    return coupon


async def load_template(db: AsyncSession, tenant_id: int, template_id: int) -> CouponTemplate:
    template = (
        await db.execute(
            select(CouponTemplate).where(
                CouponTemplate.id == template_id, CouponTemplate.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if template is None:
        raise BizError(code="TEMPLATE_NOT_FOUND", message="券模板不存在")
    return template


# ---------- 核销（三层校验） ----------

async def redeem_coupon(
    db: AsyncSession, *, tenant_id: int, staff_id: int, coupon_no: str
) -> Coupon:
    """核销：三层校验全部通过才允许，任一失败拦截。

    ③券类型不符时的拦截文案固定（需求 §4.3.4），供前端弹窗展示。
    """
    session_type_id = await get_verify_session(staff_id)
    if session_type_id is None:
        raise BizError(code="NO_VERIFY_SESSION", message="请先选择本次活动对应的活动券类型")

    coupon = (
        await db.execute(
            select(Coupon).where(Coupon.coupon_no == coupon_no.strip().upper(), Coupon.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()

    # ① 券有效（存在性/归属/状态/有效期）
    if coupon is None:
        raise BizError(code="COUPON_INVALID", message="券号无效")
    if coupon.status == "used":
        raise BizError(code="COUPON_USED", message="该券已核销")
    if coupon.status == "voided":
        raise BizError(code="COUPON_VOIDED", message="该券已作废")
    if coupon.status == "expired" or (coupon.expire_time and coupon.expire_time < datetime.now()):
        raise BizError(code="COUPON_EXPIRED", message="该券已过期，禁止核销（可手动重新赠券补发）")

    # ② 1 小时内有效签到（核销不限制分组）
    checkin = await latest_checkin(db, coupon.member_id)
    if checkin is None:
        raise BizError(code="NO_VALID_CHECKIN", message="该会员无 1 小时内有效签到记录，禁止核销")

    # ③ 券类型 = 核销端当前选定类型（强校验，防混核销）
    if coupon.coupon_type_id != session_type_id:
        raise BizError(
            code="COUPON_TYPE_MISMATCH",
            message="活动券类型与本次活动核销类型不一致，禁止核销",
        )

    coupon.status = "used"
    coupon.used_time = datetime.now()
    coupon.verify_operator_id = staff_id
    coupon.verify_coupon_type_id = session_type_id
    coupon.verify_group_id = checkin.group_id
    await db.commit()
    await db.refresh(coupon)
    return coupon


async def grant_points_for_coupon(
    db: AsyncSession, *, tenant_id: int, operator_id: int, coupon_id: int,
    points: int, remark: str,
) -> Coupon:
    """人工积分发放（核销后不自动发，支持延后补发）。"""
    coupon = (
        await db.execute(
            select(Coupon).where(Coupon.id == coupon_id, Coupon.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if coupon is None:
        raise BizError(code="COUPON_NOT_FOUND", message="券不存在", http_status=404)
    if coupon.status != "used":
        raise BizError(code="COUPON_NOT_REDEEMED", message="仅已核销的券可发放积分")
    if coupon.points_granted:
        raise BizError(code="POINTS_ALREADY_GRANTED", message="该券积分已发放，请勿重复发放")
    if points <= 0:
        raise BizError(code="POINTS_INVALID", message="积分数量必须为正数")

    member = (
        await db.execute(select(Member).where(Member.id == coupon.member_id))
    ).scalar_one()
    await record_points(
        db, member=member, delta=points, scene=SCENE_MANUAL_GRANT,
        remark=remark or "券核销积分发放", operator_id=operator_id,
    )
    coupon.points_granted = True
    coupon.points_amount = points
    coupon.points_remark = remark[:256]
    await db.commit()
    await db.refresh(coupon)
    return coupon
