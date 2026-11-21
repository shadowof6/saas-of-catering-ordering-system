"""开发调试接口（仅 DEBUG=true 注册）：模拟微信支付回调。

生产（DEBUG=false）此路由整体不存在，不可被滥用绕过支付。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BizError, ok
from app.db.session import get_db
from app.models.member import Member
from app.models.member_ext import RechargeOrder
from app.models.order import Order, OrderStatus

router = APIRouter()


@router.post("/orders/{order_id}/mock-wechat-paid")
async def mock_wechat_paid(
    order_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """模拟微信支付成功回调：将微信应付差额标记为已支付。"""
    assert settings.DEBUG, "仅限开发环境"
    order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if order is None:
        raise BizError(code="ORDER_NOT_FOUND", message="订单不存在", http_status=404)
    if order.status != OrderStatus.PENDING_PAY:
        raise BizError(code="ORDER_STATUS_ERROR", message="订单当前状态不可支付")

    paid = order.total_amount - order.balance_paid
    order.wechat_paid = paid
    order.status = OrderStatus.PAID
    order.transaction_id = "MOCK-DEBUG"
    if order.pay_type == "" or (order.balance_paid and paid):
        order.pay_type = "mixed" if order.balance_paid else "wechat"
    await db.commit()
    return ok(data={"order_no": order.order_no, "wechat_paid": paid})


@router.post("/members/{member_id}/balance")
async def debug_add_balance(
    member_id: int,
    principal: int = 0,
    bonus: int = 0,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """调试：直接给会员充余额（分），用于余额支付链路联调。"""
    assert settings.DEBUG, "仅限开发环境"
    member = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one_or_none()
    if member is None:
        raise BizError(code="MEMBER_NOT_FOUND", message="会员不存在", http_status=404)
    member.balance_principal += principal
    member.balance_bonus += bonus
    await db.commit()
    return ok(data={"balance_principal": member.balance_principal, "balance_bonus": member.balance_bonus})


@router.post("/recharge/{recharge_id}/mock-paid")
async def mock_recharge_paid(
    recharge_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """模拟储值微信支付回调：本金+赠送入账（生产由微信回调触发，逻辑移入回调处理）。"""
    assert settings.DEBUG, "仅限开发环境"
    order = (
        await db.execute(select(RechargeOrder).where(RechargeOrder.id == recharge_id))
    ).scalar_one_or_none()
    if order is None:
        raise BizError(code="ORDER_NOT_FOUND", message="储值订单不存在", http_status=404)
    if order.status == "paid":
        return ok(data={"recharge_id": order.id, "status": "paid", "idempotent": True})

    member = (
        await db.execute(select(Member).where(Member.id == order.member_id))
    ).scalar_one_or_none()
    member.balance_principal += order.price
    member.balance_bonus += order.bonus
    order.status = "paid"
    order.transaction_id = "MOCK-DEBUG"
    await db.commit()
    return ok(data={
        "recharge_id": order.id, "status": "paid",
        "balance": member.balance_principal + member.balance_bonus,
    })
