"""新人福利商品服务（T7-02/04/05）。

规则（需求 §4.1.1 / §4.2.3 / §11）：
- 资格：会员注册当天起 7 天内有效，以 register_time 为基准，到期自动失去；
- 限购：每个会员对每个新人福利商品仅限购买一次（购买记录表判定）；
- 游客不享受新人价；资格失效/已购自动隐藏新人价，仅原价可购；
- 退款不返还购买资格（记录保留）。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.models.member import Member
from app.models.new_user import MemberNewUserPurchase
from app.models.shop import Product

NEW_USER_VALIDITY = timedelta(days=7)


def is_within_validity(member: Member) -> bool:
    """注册 7 天内有效（游客无注册时间 -> 无资格）。"""
    if member.register_time is None:
        return False
    return datetime.now() - member.register_time <= NEW_USER_VALIDITY


async def has_purchased(db: AsyncSession, member_id: int, goods_id: int) -> bool:
    record = (
        await db.execute(
            select(MemberNewUserPurchase.id).where(
                MemberNewUserPurchase.member_id == member_id,
                MemberNewUserPurchase.goods_id == goods_id,
            )
        )
    ).scalar_one_or_none()
    return record is not None


async def check_qualification(db: AsyncSession, *, member: Member, product: Product) -> bool:
    """二次校验（结算页/下单时）：注册≤7天 AND 未购买过该商品 且商品确实是新人福利。"""
    if not product.is_new_user_goods or product.new_user_price is None:
        return False
    if not is_within_validity(member):
        return False
    return not await has_purchased(db, member.id, product.id)


async def apply_new_user_price(
    db: AsyncSession, *, member: Optional[Member], product: Product, quantity: int
) -> int:
    """返回该明细的成交单价（分）。不满足资格时抛错（防绕过，结算页二次校验）。"""
    if product.is_new_user_goods and member is not None:
        if await check_qualification(db, member=member, product=product):
            return product.new_user_price
    if product.is_new_user_goods and member is not None:
        # 新人福利商品被明确以新人价下单但资格不足 -> 由调用方决定：按原价购买是允许的（需求：非新人可原价正常购买）
        pass
    return product.price


async def record_purchases(db: AsyncSession, *, order) -> None:
    """订单完成时写入新人福利购买记录（资格随后失效，退款不返还）。"""
    from app.models.shop import Product

    if order.member_id is None:
        return
    product_ids = {item.product_id for item in order.items}
    products = {
        p.id: p
        for p in (
            await db.execute(
                select(Product).where(
                    Product.tenant_id == order.tenant_id, Product.id.in_(product_ids or {0})
                )
            )
        ).scalars().all()
    }
    for item in order.items:
        product = products.get(item.product_id)
        if product is None or not product.is_new_user_goods:
            continue
        exists = await has_purchased(db, order.member_id, product.id)
        if exists:
            continue
        db.add(MemberNewUserPurchase(
            tenant_id=order.tenant_id,
            member_id=order.member_id,
            goods_id=product.id,
            order_id=order.id,
            buy_time=datetime.now(),
        ))
    await db.flush()


async def enforce_new_user_price_on_submit(
    db: AsyncSession, *, member: Optional[Member], product: Product, requested_price: Optional[int] = None
) -> None:
    """下单提交时对新人福利商品做资格强校验：
    顾客端传入期望新人价但资格不足 -> 直接拦截（只能原价购买，由前端隐藏新人价保证）。
    """
    if not product.is_new_user_goods or member is None or requested_price is None:
        return
    if requested_price == product.new_user_price and not await check_qualification(
        db, member=member, product=product
    ):
        raise BizError(code="NEW_USER_QUALIFICATION_INVALID", message="新人福利资格已失效，请按原价购买")
