"""顾客小程序接口（阶段三：会员注册 / 储值 / 积分）。

T3-01：微信登录（code2session）+ 手机号绑定（短信验证 + 限流）+ 隐私协议确认；
       DEBUG 模式提供模拟登录（openid 直传），生产需真实小程序 AppID。
T3-03：储值套餐浏览、下单支付（本金+赠送入账）。
T3-04：期初积分在绑定手机号后自动认领；积分明细含期初迁移来源。

游客仍可点餐（shop.py）；本文件需登录的接口从 Authorization 解析顾客 JWT。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import jwt as pyjwt
from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import Role
from app.core.exceptions import BizError, ok
from app.core.security import create_token, decode_token
from app.api.deps import bearer_scheme
from app.db.session import get_db
from app.models.member import Member
from app.models.member_ext import PointsFlow, RechargeOrder, RechargePackage
from app.models.tenant import Tenant
from app.services.points_service import claim_initial_points
from app.services.sms_service import _RateLimited, send_code, verify_code
from app.services.wechat.client import WeChatClient

# 声明 Bearer 安全方案（auto_error=False，游客接口不受影响）：
# 让 Swagger UI 的 Authorize 值自动附加到本路由所有接口的 Authorization 头
router = APIRouter(dependencies=[Depends(bearer_scheme)])


async def resolve_tenant_h(
    x_tenant_id: int = Header(...),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    from app.api.v1.shop import resolve_tenant

    return await resolve_tenant(x_tenant_id=x_tenant_id, db=db)


async def get_optional_member(request: Request, db: AsyncSession, tenant_id: int) -> Optional[Member]:
    """从 Authorization 解析顾客 JWT；游客返回 None。"""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    try:
        payload = decode_token(auth[7:])
        if payload.get("role") != Role.CUSTOMER.value:
            return None
    except pyjwt.PyJWTError:
        return None
    return (
        await db.execute(
            select(Member).where(
                Member.id == int(payload["sub"]), Member.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()


async def require_member(request: Request, db: AsyncSession, tenant: Tenant) -> Member:
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)
    return member


def member_token(member: Member) -> dict:
    return {
        "token": create_token(user_id=member.id, role=Role.CUSTOMER, tenant_id=member.tenant_id),
        "member_id": member.id,
        "nickname": member.nickname,
        "has_phone": bool(member.phone),
    }


# ---------- 登录（T3-01） ----------

class WxLoginRequest(BaseModel):
    code: str = Field(default="", max_length=128, description="wx.login 的 code")
    debug_openid: str = Field(default="", max_length=128, description="DEBUG 专用：模拟 openid")
    nickname: str = Field(default="", max_length=64)
    privacy_agreed: bool = Field(description="隐私协议同意（授权后方可收集信息）")


@router.post("/auth/login")
async def wx_login(
    body: WxLoginRequest,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """微信登录：code -> code2session -> openid -> 查找或创建会员（记录注册时间）。"""
    if not body.privacy_agreed:
        raise BizError(code="PRIVACY_REQUIRED", message="请先同意隐私协议")

    if settings.DEBUG and body.debug_openid:
        openid = f"debug-{body.debug_openid}"
    elif body.code:
        # 生产：调用微信 code2session（商家独立小程序，appid/secret 按租户配置）
        client = WeChatClient()
        try:
            data = await client.get(
                "/sns/jscode2session",
                params={
                    "appid": tenant.wx_appid,
                    "secret": "",  # TODO(部署)：商家小程序 secret 按租户加密存储后注入
                    "js_code": body.code,
                    "grant_type": "authorization_code",
                },
            )
            openid = data["openid"]
        finally:
            await client.close()
    else:
        raise BizError(code="CODE_REQUIRED", message="缺少微信登录凭证")

    member = (
        await db.execute(
            select(Member).where(Member.openid == openid, Member.tenant_id == tenant.id)
        )
    ).scalar_one_or_none()
    if member is None:
        from app.services.seq_service import next_seq
        member = Member(
            tenant_id=tenant.id,
            seq=await next_seq(db, Member, tenant.id),
            openid=openid,
            nickname=body.nickname or f"会员{openid[-4:]}",
            register_time=datetime.now(),  # 新人福利 7 天资格判定基准（T7-02）
        )
        db.add(member)
        await db.commit()
        await db.refresh(member)
    return ok(data=member_token(member))


class SmsCodeRequest(BaseModel):
    phone: str = Field(pattern=r"^1\d{10}$")


@router.post("/auth/sms-code")
async def request_sms_code(
    body: SmsCodeRequest,
    tenant: Tenant = Depends(resolve_tenant_h),
) -> dict:
    """发送短信验证码（同号 60 秒限流；DEBUG 返回验证码供联调）。"""
    try:
        result = await send_code(body.phone)
    except _RateLimited:
        raise BizError(code="SMS_TOO_FREQUENT", message="发送过于频繁，请稍后再试")
    return ok(data=result)


class BindPhoneRequest(BaseModel):
    phone: str = Field(pattern=r"^1\d{10}$")
    sms_code: str = Field(min_length=4, max_length=6)


@router.post("/auth/phone-login")
async def phone_login(
    body: BindPhoneRequest,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """手机号验证码登录/注册（一个手机号 = 一个会员）。

    - 该手机号已有会员 → 直接登录返回该会员 token；
    - 没有会员 → 注册新会员（register_time 记录当下，开启 7 天新人资格）。
    """
    if not await verify_code(body.phone, body.sms_code):
        raise BizError(code="SMS_CODE_WRONG", message="验证码错误或已过期")

    member = (
        await db.execute(
            select(Member).where(Member.phone == body.phone, Member.tenant_id == tenant.id)
        )
    ).scalars().first()
    if member is None:
        from datetime import datetime

        from app.services.seq_service import next_seq

        member = Member(
            tenant_id=tenant.id,
            seq=await next_seq(db, Member, tenant.id),
            phone=body.phone,
            nickname=f"{body.phone[:3]}****{body.phone[-4:]}",
            register_time=datetime.now(),
        )
        db.add(member)
        await db.commit()
        await db.refresh(member)
        # 注册即可自动认领期初积分（T3-04）
        await claim_initial_points(db, member=member)
    return ok(data=member_token(member))


@router.post("/auth/bind-phone")
async def bind_phone(
    body: BindPhoneRequest,
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """绑定手机号：短信校验通过后写入，并自动认领期初积分（T3-04）。"""
    member = await require_member(request, db, tenant)
    if not await verify_code(body.phone, body.sms_code):
        raise BizError(code="SMS_CODE_WRONG", message="验证码错误或已过期")

    # 手机号为唯一身份（一个手机号 = 一个会员）：已被其他会员绑定时拒绝
    others = (
        await db.execute(
            select(Member).where(
                Member.tenant_id == tenant.id,
                Member.phone == body.phone,
                Member.id != member.id,
            )
        )
    ).scalars().all()
    if others:
        raise BizError(
            code="PHONE_ALREADY_BOUND",
            message="该手机号已绑定其他会员，请使用「手机号登录」进入原账号",
        )

    member.phone = body.phone
    await db.commit()
    claimed = await claim_initial_points(db, member=member)
    message = "绑定成功"
    if claimed:
        message += f"，自动认领期初积分 {claimed} 分"
    return ok(data={
        **member_token(member),
        "initial_points_claimed": claimed,
        "message": message,
    })


# ---------- 会员信息 ----------

@router.get("/member/me")
async def member_me(
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)
    return ok(data={
        "member_id": member.id,
        "seq": member.seq or 0,
        "nickname": member.nickname,
        "phone": member.phone,
        # 余额底层分账、前端合并展示（需求 §6）
        "balance": member.balance_principal + member.balance_bonus,
        "balance_principal": member.balance_principal,
        "balance_bonus": member.balance_bonus,
        "points": member.points,
        "register_time": member.register_time.isoformat() if member.register_time else None,
    })


# ---------- 积分明细 ----------

@router.get("/points/flows")
async def points_flows(
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """个人积分明细（含期初迁移来源展示，需求 §4.2.5）。"""
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)
    flows = (
        await db.execute(
            select(PointsFlow)
            .where(PointsFlow.member_id == member.id)
            .order_by(PointsFlow.id.desc())
            .limit(100)
        )
    ).scalars().all()
    scene_text = {
        "manual_grant": "商家发放", "manual_deduct": "商家扣减", "initial_migration": "期初迁移",
    }
    return ok(data={
        "points": member.points,
        "items": [
            {
                "delta": f.delta,
                "balance_after": f.balance_after,
                "scene": f.scene,
                "scene_text": scene_text.get(f.scene, f.scene),
                "remark": f.remark,
                "create_time": f.create_time.isoformat() if f.create_time else None,
            }
            for f in flows
        ],
    })


# ---------- 储值（T3-03） ----------

@router.get("/recharge/packages")
async def recharge_packages(
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    packages = (
        await db.execute(
            select(RechargePackage).where(
                RechargePackage.tenant_id == tenant.id, RechargePackage.is_enabled.is_(True)
            ).order_by(RechargePackage.price)
        )
    ).scalars().all()
    return ok(data=[
        {"id": p.id, "name": p.name, "price": p.price, "bonus": p.bonus} for p in packages
    ])


class RechargeRequest(BaseModel):
    package_id: int


@router.post("/recharge/orders")
async def create_recharge(
    body: RechargeRequest,
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """创建储值订单：支付成功后 price 入本金、bonus 入赠送（回调确认，平台不触碰资金）。"""
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)

    package = (
        await db.execute(
            select(RechargePackage).where(
                RechargePackage.id == body.package_id,
                RechargePackage.tenant_id == tenant.id,
                RechargePackage.is_enabled.is_(True),
            )
        )
    ).scalar_one_or_none()
    if package is None:
        raise BizError(code="PACKAGE_NOT_FOUND", message="储值套餐不存在")

    order = RechargeOrder(
        tenant_id=tenant.id,
        member_id=member.id,
        package_id=package.id,
        package_name=package.name,
        price=package.price,
        bonus=package.bonus,
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)
    data = {"recharge_id": order.id, "price": order.price, "bonus": order.bonus, "status": order.status}
    if settings.DEBUG:
        data["mock_pay_url"] = f"/api/v1/debug/recharge/{order.id}/mock-paid"
    return ok(data=data)


# ---------- 活动券中心（T4-07，开关开启才展示入口） ----------

@router.get("/coupons")
async def my_coupons(
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """我的活动券：按状态分组展示，每券带券类型（需求 §4.2.4）。"""
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)

    from app.models.activity import Coupon, CouponTemplate

    coupons = (
        await db.execute(
            select(Coupon).where(
                Coupon.member_id == member.id, Coupon.tenant_id == tenant.id
            ).order_by(Coupon.id.desc())
        )
    ).scalars().all()
    templates = {
        t.id: t.name
        for t in (
            await db.execute(select(CouponTemplate).where(CouponTemplate.tenant_id == tenant.id))
        ).scalars().all()
    }
    status_text = {"unused": "未使用", "used": "已核销", "voided": "已作废", "expired": "已过期"}
    return ok(data=[
        {
            "coupon_no": c.coupon_no,
            "template_name": templates.get(c.template_id, c.template_id),
            "coupon_type_id": c.coupon_type_id,
            "status": c.status,
            "status_text": status_text.get(c.status, c.status),
            # 已核销且未发积分 -> 前端展示「待商家发放积分」
            "waiting_points": c.status == "used" and not c.points_granted,
            "points_amount": c.points_amount,
            "expire_time": c.expire_time.isoformat() if c.expire_time else None,
        }
        for c in coupons
    ])


# ---------- 活动区签到（T4-02） ----------

class CheckInRequest(BaseModel):
    seat_token: str = Field(min_length=1)


@router.post("/check-in")
async def do_check_in(
    body: CheckInRequest,
    request: Request,
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """活动区坐席码签到：1 小时有效，重复签到覆盖刷新（需求 §4.1.8）。堂食码无签到。"""
    member = await get_optional_member(request, db, tenant.id)
    if member is None:
        raise BizError(code="UNAUTHORIZED", message="请先登录会员", http_status=401)

    from app.models.seat import Seat
    from app.services.coupon_service import check_in as do_check_in_service

    # 开关关闭 = 纯点餐模式，签到整体停用（T4-09，后端强制防止绕过前端）
    from app.models.tenant import StoreConfig
    config = (
        await db.execute(select(StoreConfig).where(StoreConfig.tenant_id == tenant.id))
    ).scalar_one_or_none()
    if config is None or not config.is_activity_enable:
        raise BizError(code="ACTIVITY_DISABLED", message="门店活动未开启，无法签到")

    seat = (
        await db.execute(select(Seat).where(Seat.token == body.seat_token, Seat.tenant_id == tenant.id))
    ).scalar_one_or_none()
    if seat is None or not seat.is_enabled:
        raise BizError(code="SEAT_INVALID", message="坐席码无效")
    if seat.group_id is None:
        raise BizError(code="NOT_ACTIVITY_SEAT", message="堂食坐席无签到能力，请扫描活动区坐席码")

    record = await do_check_in_service(db, member=member, seat=seat)
    # 返回分组名称，让顾客/店员明确本次签到归属（需求 §4.1.8 签到绑定分组）
    from app.models.activity_group import ActivityGroup
    group = (
        await db.execute(select(ActivityGroup).where(ActivityGroup.id == record.group_id))
    ).scalar_one_or_none()
    group_name = group.name if group else f"分组{record.group_id}"
    return ok(data={
        "seat_name": seat.name,
        "group_name": group_name,
        "check_in_time": record.check_in_time.isoformat(),
        "group_id": record.group_id,
        "valid_until": (record.check_in_time.replace(microsecond=0)).isoformat(),
        "message": f"签到成功（{group_name} · {seat.name}），有效期 1 小时",
    })


# ---------- 活动发布列表（T4-08，仅展示） ----------

@router.get("/activities")
async def published_activities(
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """活动发布（开关开启才展示入口；纯展示，无任何线上奖励绑定）。"""
    from app.models.activity import StoreActivity

    acts = (
        await db.execute(
            select(StoreActivity).where(
                StoreActivity.tenant_id == tenant.id, StoreActivity.is_published.is_(True)
            ).order_by(StoreActivity.id.desc())
        )
    ).scalars().all()
    return ok(data=[
        {
            "id": a.id, "name": a.name,
            "start_time": a.start_time.isoformat() if a.start_time else None,
            "end_time": a.end_time.isoformat() if a.end_time else None,
            "rule_desc": a.rule_desc,
        }
        for a in acts
    ])

# ---------- 积分榜单（T6-04/05：仅数据展示，无任何系统奖励） ----------

@router.get("/leaderboard")
async def leaderboard(
    request: Request,
    period: str = "week",
    tenant: Tenant = Depends(resolve_tenant_h),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """周/月/季度积分榜：聚合周期内积分流水净增，昵称直接展示（需求 §4.1.7 不脱敏）。

    遵守商家榜单开关；榜单仅展示，无任何线上奖励。
    """
    from datetime import datetime, timedelta

    from sqlalchemy import func

    from app.models.member_ext import PointsFlow
    from app.models.tenant import StoreConfig

    config = (
        await db.execute(select(StoreConfig).where(StoreConfig.tenant_id == tenant.id))
    ).scalar_one_or_none()
    switches = {
        "week": config.leaderboard_weekly if config else True,
        "month": config.leaderboard_monthly if config else True,
        "quarter": config.leaderboard_quarterly if config else True,
    }
    if period not in switches:
        raise BizError(code="PERIOD_INVALID", message="period 取值：week / month / quarter")
    if not switches[period]:
        return ok(data={"enabled": False, "items": []})

    now = datetime.now()
    if period == "week":
        start = now - timedelta(days=now.weekday())
    elif period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        quarter_month = 3 * ((now.month - 1) // 3) + 1
        start = now.replace(month=quarter_month, day=1, hour=0, minute=0, second=0, microsecond=0)
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)

    # 优先读定时任务写入的快照（需求 §10）；快照缺失时回退实时计算
    from app.models.leaderboard import LeaderboardSnapshot

    snapshots = (
        await db.execute(
            select(LeaderboardSnapshot)
            .where(
                LeaderboardSnapshot.tenant_id == tenant.id,
                LeaderboardSnapshot.period == period,
                LeaderboardSnapshot.period_start == start,
            )
            .order_by(LeaderboardSnapshot.rank)
        )
    ).scalars().all()
    if snapshots:
        items = [
            {"rank": sp.rank, "member_id": sp.member_id, "nickname": sp.nickname, "gained": sp.gained}
            for sp in snapshots
        ]
    else:
        rows = (
            await db.execute(
                select(PointsFlow.member_id, func.sum(PointsFlow.delta).label("gained"))
                .join(Member, Member.id == PointsFlow.member_id)
                .where(PointsFlow.tenant_id == tenant.id, PointsFlow.create_time >= start)
                .group_by(PointsFlow.member_id)
                .order_by(func.sum(PointsFlow.delta).desc())
                .limit(50)
            )
        ).all()
        items = []
        for rank, (mid, gained) in enumerate(rows, start=1):
            m = await db.get(Member, mid)
            items.append({"rank": rank, "member_id": mid, "nickname": m.nickname if m else str(mid), "gained": int(gained)})
    return ok(data={"enabled": True, "period": period, "items": items})
