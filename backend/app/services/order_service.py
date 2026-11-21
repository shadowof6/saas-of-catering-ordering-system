"""订单服务（T2-05 / T2-06 / T2-07）。

核心规则（需求 §2 / §11）：
- 提交订单前必须选择堂食/打包（order_type 必填，后端再校验）；
- 堂食可关联坐席（坐席码 token 换取）；打包无需坐席；
- 支付：余额优先抵扣、不足微信补付；余额底层先扣赠送再扣本金（前端合并展示）；
- 游客无余额，全额走微信支付；
- 下单扣减库存（不限库存商品除外），取消/超时未支付归还（定时任务阶段后续接入）。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.models.member import Member
from app.models.order import Order, OrderItem, OrderStatus, PayType
from app.models.seat import Seat
from app.models.shop import Product

logger = logging.getLogger("order")


@dataclass
class CartLine:
    product_id: int
    quantity: int


async def resolve_seat(db: AsyncSession, tenant_id: int, seat_token: Optional[str]) -> Optional[Seat]:
    """堂食坐席码 token 换取坐席；打包订单不传。"""
    if not seat_token:
        return None
    seat = (
        await db.execute(
            select(Seat).where(Seat.token == seat_token, Seat.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if seat is None or not seat.is_enabled:
        raise BizError(code="SEAT_INVALID", message="坐席码无效，请重新扫码")
    return seat


async def create_order(
    db: AsyncSession,
    *,
    tenant_id: int,
    order_type: str,
    lines: List[CartLine],
    member: Optional[Member],
    seat: Optional[Seat],
    remark: str = "",
) -> Order:
    """创建订单（待支付）。库存校验 + 价格快照。"""
    if order_type not in ("dine_in", "takeaway"):
        raise BizError(code="ORDER_TYPE_REQUIRED", message="请选择订单类型：堂食 / 打包")
    # 需求 §4.2.3：堂食「可关联」坐席（扫码自动带入），非强制；打包不带坐席
    if order_type == "takeaway" and seat is not None:
        raise BizError(code="ORDER_TYPE_CONFLICT", message="打包订单无需坐席")
    if not lines:
        raise BizError(code="EMPTY_CART", message="购物车为空")

    # 批量取商品并校验
    product_ids = [line.product_id for line in lines]
    products = {
        p.id: p
        for p in (
            await db.execute(
                select(Product).where(
                    Product.tenant_id == tenant_id, Product.id.in_(product_ids)
                )
            )
        ).scalars().all()
    }

    order = Order(
        tenant_id=tenant_id,
        order_no=Order.gen_order_no(tenant_id),
        order_type=order_type,
        member_id=member.id if member else None,
        seat_id=seat.id if seat else None,
        remark=remark[:256],
    )
    total = 0
    items: List[OrderItem] = []
    for line in lines:
        product = products.get(line.product_id)
        if product is None or not product.is_on_sale:
            raise BizError(code="PRODUCT_UNAVAILABLE", message="包含已下架或无效商品")
        if product.stock >= 0 and product.stock < line.quantity:
            raise BizError(code="STOCK_NOT_ENOUGH", message=f"「{product.name}」库存不足")
        if product.stock >= 0:
            product.stock -= line.quantity
        # 新人福利价（T7-04）：资格满足用新人价，否则原价（结算页二次校验防线）
        from app.services.new_user_service import apply_new_user_price
        unit_price = await apply_new_user_price(db, member=member, product=product, quantity=line.quantity)
        amount = unit_price * line.quantity
        total += amount
        items.append(OrderItem(
            order_id=0,  # flush 后回填
            tenant_id=tenant_id,
            product_id=product.id,
            name=product.name,
            price=unit_price,
            quantity=line.quantity,
            amount=amount,
        ))

    order.total_amount = total
    db.add(order)
    await db.flush()
    for item in items:
        item.order_id = order.id
        db.add(item)
    await db.commit()
    await db.refresh(order)
    return order


@dataclass
class PayResult:
    order: Order
    balance_paid: int
    wechat_needed: int


async def pay_order_balance_first(
    db: AsyncSession, *, order: Order, member: Optional[Member]
) -> PayResult:
    """余额优先支付（T2-07）：合并余额先抵扣，差额走微信补付。

    余额扣减顺序：先扣赠送、再扣本金（保护商家实收，赠送优先消耗）。
    返回微信应付差额；游客差额为全额。
    """
    if order.status != OrderStatus.PENDING_PAY:
        raise BizError(code="ORDER_STATUS_ERROR", message="订单当前状态不可支付")

    balance_available = (member.balance_bonus + member.balance_principal) if member else 0
    balance_use = min(balance_available, order.total_amount)
    wechat_needed = order.total_amount - balance_use

    if balance_use > 0:
        # 先扣赠送，再扣本金；拆分记录到订单（退款按原路退回）
        bonus_pay = min(member.balance_bonus, balance_use)
        principal_pay = balance_use - bonus_pay
        member.balance_bonus -= bonus_pay
        member.balance_principal -= principal_pay
        order.balance_paid = balance_use
        order.balance_paid_bonus = bonus_pay
        order.balance_paid_principal = principal_pay

    if wechat_needed == 0:
        order.pay_type = PayType.BALANCE if balance_use == order.total_amount else PayType.MIXED
        order.status = OrderStatus.PAID
    elif member is None or balance_use == 0:
        order.pay_type = PayType.WECHAT
        order.wechat_paid = wechat_needed  # 记录应付；实际支付回调确认（见下）
        # 微信支付通道（T0-07 骨架）：商户证书就绪后此处发起 jsapi 下单，
        # 支付成功由回调将状态置为 PAID。DEBUG 模式可用 mock-pay 模拟回调。
        order.status = OrderStatus.PAID if _wechat_pay_ready() else OrderStatus.PENDING_PAY
        if order.status != OrderStatus.PAID:
            logger.warning("微信支付通道未配置，订单 %s 保持待支付", order.order_no)
    else:
        order.pay_type = PayType.MIXED

    await db.commit()
    await db.refresh(order)
    return PayResult(order=order, balance_paid=balance_use, wechat_needed=wechat_needed)


def _wechat_pay_ready() -> bool:
    """微信支付商户证书是否已配置（T0-07 骨架阶段恒为 False）。"""
    return False


async def refund_order(db: AsyncSession, order: Order) -> None:
    """订单退款（T2-09）。

    资金规则：
    - 余额部分：退回会员余额（原路：本金/赠送按支付时拆分口径退回，简化为按赠送优先退）；
    - 微信部分：商户证书就绪后调用微信退款 API（阶段二支付联调时接入）；
    - 已赠送活动券自动作废（阶段四 T4 退款规则，此处预留调用点）；
    - 已发放积分由商家手动扣回（阶段六，无自动积分逻辑）。
    """
    if order.status not in (OrderStatus.PAID, OrderStatus.COMPLETED):
        raise BizError(code="ORDER_STATUS_ERROR", message="订单当前状态不可退款")

    if order.member_id and order.balance_paid > 0:
        member = (
            await db.execute(select(Member).where(Member.id == order.member_id))
        ).scalar_one_or_none()
        if member:
            # 原路退回：按支付时的拆分记录（本金/赠送）归还
            member.balance_principal += order.balance_paid_principal
            member.balance_bonus += order.balance_paid_bonus

    # TODO(阶段二支付联调)：微信部分调用 WeChatPayService.refund
    # 退款规则（需求 §4.1.5）：已赠送活动券自动作废（已核销的券已消费完毕，不追溯）
    from app.models.activity import Coupon

    gifted = (
        await db.execute(
            select(Coupon).where(
                Coupon.source_order_id == order.id,
                Coupon.status == "unused",
            )
        )
    ).scalars().all()
    for coupon in gifted:
        coupon.status = "voided"

    order.status = OrderStatus.REFUNDED
    await db.commit()
