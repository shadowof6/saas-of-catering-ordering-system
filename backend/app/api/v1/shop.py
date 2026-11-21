"""顾客小程序接口（阶段二：点餐与支付）。

游客可点餐（需求 §4.2.2 不强制注册）：
- 请求头 X-Tenant-Id 标识商家（方案 B：一商一独立小程序，租户由小程序配置写入）；
- 携带顾客 token 时（阶段三微信登录后签发）自动关联会员，享受余额优先支付；
- 游客下单全额微信支付。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BizError, ok
from app.models.member import Member
from app.models.order import Order, OrderStatus
from app.models.seat import Seat
from app.models.shop import Category, Product
from app.models.tenant import Tenant
from app.schemas.shop import OrderOut, OrderSubmitRequest
from app.db.session import get_db
from app.services.order_service import CartLine, create_order, pay_order_balance_first, resolve_seat

router = APIRouter()


async def resolve_tenant(
    x_tenant_id: int = Header(..., description="商家租户ID（小程序配置注入）"),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == x_tenant_id))
    ).scalar_one_or_none()
    if tenant is None or not tenant.is_enabled:
        raise BizError(code="TENANT_UNAVAILABLE", message="商家暂不可用", http_status=403)
    return tenant


async def resolve_optional_member(
    request: Request, db: AsyncSession, tenant_id: int
) -> Optional[Member]:
    """解析顾客会员：优先顾客 JWT（T3-01 签发）；DEBUG 模式回退 X-Debug-Member-Id 联调。"""
    # 1) 顾客 JWT
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        from app.core.constants import Role
        from app.core.security import decode_token

        import jwt as pyjwt

        try:
            payload = decode_token(auth[7:])
            if payload.get("role") == Role.CUSTOMER.value:
                return (
                    await db.execute(
                        select(Member).where(
                            Member.id == int(payload["sub"]), Member.tenant_id == tenant_id
                        )
                    )
                ).scalar_one_or_none()
        except pyjwt.PyJWTError:
            pass

    # 2) DEBUG 联调头（仅开发环境）
    debug_member_id = request.headers.get("X-Debug-Member-Id") if settings.DEBUG else None
    if debug_member_id:
        return (
            await db.execute(
                select(Member).where(Member.id == int(debug_member_id), Member.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
    return None


@router.get("/activity-switch")
async def public_activity_switch(
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """顾客端启动时读取：开关关闭则隐藏活动券/积分/榜单/活动入口（T4-09）。"""
    from app.models.tenant import StoreConfig
    from app.core.redis import safe_get

    cached = await safe_get(f"store:activity_switch:{tenant.id}")
    if cached is None:
        config = (
            await db.execute(
                select(StoreConfig).where(StoreConfig.tenant_id == tenant.id)
            )
        ).scalar_one_or_none()
        cached = "1" if config and config.is_activity_enable else "0"
    return ok(data={"is_activity_enable": cached == "1"})


# ---------- 浏览 ----------

@router.get("/categories")
async def shop_categories(
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cats = (
        await db.execute(
            select(Category)
            .where(Category.tenant_id == tenant.id, Category.status == "enabled")
            .order_by(Category.sort, Category.id)
        )
    ).scalars().all()
    return ok(data=[{"id": c.id, "name": c.name} for c in cats])


@router.get("/products")
async def shop_products(
    request: Request,
    category_id: int = 0,
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """在售商品列表（顾客端只读：仅上架商品；新人价仅对有资格会员下发）。"""
    query = select(Product).where(
        Product.tenant_id == tenant.id, Product.is_on_sale.is_(True)
    )
    if category_id:
        query = query.where(Product.category_id == category_id)
    products = (await db.execute(query.order_by(Product.sort, Product.id))).scalars().all()

    # 新人福利价（T7-04）：有资格的会员展示新人价+标签；游客/无资格仅原价
    member = await resolve_optional_member(request, db, tenant.id)
    from app.services.new_user_service import check_qualification
    items = []
    for p in products:
        item = {
            "id": p.id,
            "category_id": p.category_id,
            "name": p.name,
            "image": p.image,
            "price": p.price,
            "stock": p.stock,
            "is_new_user_goods": p.is_new_user_goods,
        }
        if p.is_new_user_goods and member is not None and await check_qualification(db, member=member, product=p):
            item["new_user_price"] = p.new_user_price  # 有资格才下发新人价
        items.append(item)
    return ok(data=items)


@router.get("/seat")
async def seat_info(
    c: str,
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """扫码进入：坐席码 token 换坐席信息（堂食码直达点餐页，阶段四活动区码分流）。"""
    seat = (
        await db.execute(select(Seat).where(Seat.token == c, Seat.tenant_id == tenant.id))
    ).scalar_one_or_none()
    if seat is None or not seat.is_enabled:
        raise BizError(code="SEAT_INVALID", message="坐席码无效，请联系店家")
    # 返回分组名，让顾客端明确坐席归属（需求 §4.1.8）
    group_name = ""
    if seat.group_id is not None:
        from app.models.activity_group import ActivityGroup
        group = (
            await db.execute(select(ActivityGroup).where(ActivityGroup.id == seat.group_id))
        ).scalar_one_or_none()
        group_name = group.name if group else ""
    return ok(data={
        "id": seat.id, "name": seat.name,
        "is_activity": seat.group_id is not None,
        "group_name": group_name,
    })


# ---------- 点餐与支付 ----------

@router.post("/orders", status_code=201)
async def submit_order(
    body: OrderSubmitRequest,
    request: Request,
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """提交订单（T2-05/06）：order_type 必选（Schema 校验，缺失 422）。

    游客可下单（需求 §2/§4.2.2/§8：默认游客点餐不强制注册）；游客原价、微信支付，
    会员余额优先并享受新人价/赠券。
    """
    member = await resolve_optional_member(request, db, tenant.id)
    seat = await resolve_seat(db, tenant.id, body.seat_token)
    order = await create_order(
        db,
        tenant_id=tenant.id,
        order_type=body.order_type,
        lines=[CartLine(product_id=i.product_id, quantity=i.quantity) for i in body.items],
        member=member,
        seat=seat,
        remark=body.remark,
    )
    return ok(data=OrderOut.model_validate(order).model_dump())


@router.post("/orders/{order_id}/pay")
async def pay_order(
    order_id: int,
    request: Request,
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """支付（T2-07）：余额优先抵扣，不足微信补付；游客全额微信支付。

    微信部分：商户证书就绪后返回 wx.requestPayment 参数；当前骨架返回
    pending_pay 状态 + 提示（DEBUG 下可用 /debug/mock-pay 模拟支付回调）。
    """
    order = (
        await db.execute(
            select(Order).where(Order.id == order_id, Order.tenant_id == tenant.id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise BizError(code="ORDER_NOT_FOUND", message="订单不存在", http_status=404)

    member = await resolve_optional_member(request, db, tenant.id)
    result = await pay_order_balance_first(db, order=order, member=member)
    data = OrderOut.model_validate(result.order).model_dump()
    if result.wechat_needed > 0 and result.order.status == OrderStatus.PENDING_PAY:
        data["wechat_hint"] = "微信支付通道未配置（阶段二联调时接入），订单保持待支付"
    return ok(data=data)


# ---------- 订单查询 ----------

@router.get("/orders/lookup")
async def lookup_order(
    order_no: str,
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """游客凭订单号查单（下单成功弹窗中的订单号即查询凭证）。

    权限说明：必须提供完整订单号（模糊查询不开放），订单号本身即临时凭证。
    """
    from app.models.order import Order
    from app.schemas.shop import OrderOut

    order = (
        await db.execute(
            select(Order).where(
                Order.order_no == order_no.strip(), Order.tenant_id == tenant.id
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise BizError(code="ORDER_NOT_FOUND", message="订单号不存在", http_status=404)
    return ok(data=OrderOut.model_validate(order).model_dump())


# ---------- 订单查询 ----------

@router.get("/orders")
async def my_orders(
    request: Request,
    status: str = "",
    tenant: Tenant = Depends(resolve_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """我的订单（需会员登录）：支持状态筛选。"""
    member = await resolve_optional_member(request, db, tenant.id)
    if member is None:
        return ok(data=[])
    query = select(Order).where(
        Order.tenant_id == tenant.id, Order.member_id == member.id
    )
    if status:
        query = query.where(Order.status == status)
    orders = (
        await db.execute(query.order_by(Order.id.desc()).limit(50))
    ).scalars().all()
    return ok(data=[OrderOut.model_validate(o).model_dump() for o in orders])
