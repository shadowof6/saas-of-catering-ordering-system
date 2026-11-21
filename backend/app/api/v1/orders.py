"""订单管理（T2-09）：商家后台列表、order_type 筛选、完成、退款、推送打印。"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.member import Member
from app.models.order import Order, OrderItem, OrderStatus
from app.schemas.shop import OrderOut
from app.services.operation_log import record_operation
from app.services.order_service import refund_order
from app.services.print_service import enqueue_print, mark_printed

router = APIRouter(dependencies=[Depends(owner_only)])


async def _get_order(db: AsyncSession, tenant_id: int, order_id: int) -> Order:
    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.id == order_id, Order.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise BizError(code="ORDER_NOT_FOUND", message="订单不存在", http_status=404)
    return order


@router.get("")
async def list_orders(
    order_type: str = "",
    status: str = "",
    page: int = 1,
    page_size: int = 20,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """订单列表：支持 order_type（堂食/打包）与状态筛选（需求 §9.1）。"""
    query = select(Order).where(Order.tenant_id == ctx.tenant_id)
    if order_type:
        query = query.where(Order.order_type == order_type)
    if status:
        query = query.where(Order.status == status)
    total = len((await db.execute(query.with_only_columns(Order.id))).all())
    orders = (
        await db.execute(
            query.options(selectinload(Order.items))
            .order_by(Order.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().unique().all()
    return ok(data={
        "total": total,
        "items": [OrderOut.model_validate(o).model_dump() for o in orders],
    })


@router.post("/{order_id}/complete")
async def complete_order(
    order_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await _get_order(db, ctx.tenant_id, order_id)
    if order.status != OrderStatus.PAID:
        raise BizError(code="ORDER_STATUS_ERROR", message="仅已支付订单可完成")
    order.status = OrderStatus.COMPLETED
    # 新人福利购买记录（T7-03）：写入后资格失效，退款不返还（T7-05）
    from app.services.new_user_service import record_purchases
    await record_purchases(db, order=order)
    # 消费赠券（T4-05）：订单完成按商品配置自动赠送活动券（需归属会员的订单）
    gift_nos = await _gift_coupons_for_order(db, order)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="order.complete", target_type="order", target_id=order.id,
        detail={"order_no": order.order_no, "gift_coupons": gift_nos},
        client_ip=request.client.host if request.client else "",
    )
    message = "订单已完成" + (f"，自动赠券 {len(gift_nos)} 张" if gift_nos else "")
    return ok(data={"gift_coupons": gift_nos}, message=message)


async def _gift_coupons_for_order(db: AsyncSession, order) -> List[str]:
    """按订单商品的赠券配置发券：单品配置优先，其次分类配置；游客订单无券（无归属会员）。"""
    if order.member_id is None:
        return []

    from app.models.shop import Category, Product
    from app.services.coupon_service import issue_coupon, load_template

    product_ids = [item.product_id for item in order.items]
    products = {
        p.id: p
        for p in (
            await db.execute(
                select(Product).where(Product.tenant_id == order.tenant_id, Product.id.in_(product_ids or {0}))
            )
        ).scalars().all()
    }
    category_ids = {p.category_id for p in products.values()}
    categories = {
        c.id: c
        for c in (
            await db.execute(
                select(Category).where(Category.tenant_id == order.tenant_id, Category.id.in_(category_ids or {0}))
            )
        ).scalars().all()
    }
    member = (
        await db.execute(select(Member).where(Member.id == order.member_id))
    ).scalar_one_or_none()
    if member is None:
        return []

    gift_nos: List[str] = []
    for item in order.items:
        product = products.get(item.product_id)
        if product is None:
            continue
        template_id = product.gift_coupon_template_id or categories.get(product.category_id) and categories[product.category_id].gift_coupon_template_id
        count = product.gift_coupon_count or (
            (categories.get(product.category_id).gift_coupon_count or 0)
            if categories.get(product.category_id) and not product.gift_coupon_template_id else 0
        )
        if not template_id or not count:
            continue
        try:
            template = await load_template(db, order.tenant_id, template_id)
        except BizError:
            continue  # 模板被删除/停用则跳过，不阻断订单完成
        for _ in range(min(count, 20)):  # 防御性上限
            coupon = await issue_coupon(
                db, tenant_id=order.tenant_id, template=template,
                member=member, source="gift", order_id=order.id,
            )
            gift_nos.append(coupon.coupon_no)
    return gift_nos


@router.post("/{order_id}/close")
async def close_order(
    order_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """关闭待支付订单：归还扣减的库存；已支付/已完成订单不可关闭（走退款）。"""
    order = await _get_order(db, ctx.tenant_id, order_id)
    if order.status != OrderStatus.PENDING_PAY:
        raise BizError(code="ORDER_STATUS_ERROR", message="仅待支付订单可关闭")

    # 归还库存
    from app.models.shop import Product

    for item in order.items:
        product = (
            await db.execute(
                select(Product).where(
                    Product.id == item.product_id, Product.tenant_id == ctx.tenant_id
                )
            )
        ).scalar_one_or_none()
        if product and product.stock >= 0:
            product.stock += item.quantity
    order.status = OrderStatus.CLOSED
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="order.close", target_type="order", target_id=order.id,
        detail={"order_no": order.order_no}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="订单已关闭，库存已归还")


@router.post("/{order_id}/mock-paid")
async def mock_order_paid(
    order_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """【仅开发环境】模拟顾客微信支付成功：等价于 debug 回调，方便后台演示流程。"""
    from app.core.config import settings

    if not settings.DEBUG:
        raise BizError(code="FORBIDDEN", message="仅开发环境可用", http_status=403)
    order = await _get_order(db, ctx.tenant_id, order_id)
    if order.status != OrderStatus.PENDING_PAY:
        raise BizError(code="ORDER_STATUS_ERROR", message="仅待支付订单可执行")
    order.wechat_paid = order.total_amount - order.balance_paid
    order.status = OrderStatus.PAID
    order.transaction_id = "MOCK-ADMIN"
    if not order.pay_type:
        order.pay_type = "wechat"
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="order.mock_paid", target_type="order", target_id=order.id,
        detail={"order_no": order.order_no}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已模拟支付成功")


@router.post("/{order_id}/refund")
async def refund(
    order_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """退款：余额原路退回；已赠活动券作废（阶段四接入）；积分商家手动扣回（无自动逻辑）。"""
    order = await _get_order(db, ctx.tenant_id, order_id)
    await refund_order(db, order)
    await record_operation(
        db, ctx=ctx, action="order.refund", target_type="order", target_id=order.id,
        detail={"order_no": order.order_no, "total_amount": order.total_amount},
        client_ip=request.client.host if request.client else "",
    )
    return ok(message="订单已退款")


@router.post("/{order_id}/print")
async def print_order(
    order_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """推送后厨打印：生成打印任务（打包小票自动带【打包】标识）。"""
    order = await _get_order(db, ctx.tenant_id, order_id)
    job = await enqueue_print(db, order)
    await mark_printed(db, job, gateway="local-gateway")  # 部署侧网关对接后改为真实状态
    await record_operation(
        db, ctx=ctx, action="order.print", target_type="order", target_id=order.id,
        detail={"order_no": order.order_no}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"job_id": job.id, "ticket": job.ticket_content})
