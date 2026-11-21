"""订单模型（T2-05 / T2-06 / T2-09）。

需求 §6：订单表新增 order_type（dine_in 堂食 / takeaway 打包），
提交订单前必选，订单持久保存类型，小票打印区分标识。
"""
from __future__ import annotations

import secrets
import time
from typing import Optional

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TenantBase


class OrderStatus:
    PENDING_PAY = "pending_pay"    # 待支付
    PAID = "paid"                  # 已支付（待后厨/制作中）
    COMPLETED = "completed"        # 已完成
    REFUNDED = "refunded"          # 已退款
    CLOSED = "closed"              # 已关闭


class PayType:
    BALANCE = "balance"   # 余额全额
    WECHAT = "wechat"     # 微信全额（游客）
    MIXED = "mixed"       # 余额优先 + 微信补付


class Order(TenantBase):
    __tablename__ = "order"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, comment="商户订单号（含租户前缀）")
    order_type: Mapped[str] = mapped_column(String(16), comment="dine_in 堂食 / takeaway 打包（必选，提交前校验）")
    status: Mapped[str] = mapped_column(String(16), default=OrderStatus.PENDING_PAY, index=True, comment="订单状态")

    member_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="会员ID（游客为空）")
    seat_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="坐席ID（堂食关联）")

    total_amount: Mapped[int] = mapped_column(Integer, default=0, comment="订单总额（分）")
    balance_paid: Mapped[int] = mapped_column(Integer, default=0, comment="余额支付部分（分）")
    balance_paid_bonus: Mapped[int] = mapped_column(Integer, default=0, comment="余额支付-赠送部分（分，退款原路依据）")
    balance_paid_principal: Mapped[int] = mapped_column(Integer, default=0, comment="余额支付-本金部分（分，退款原路依据）")
    wechat_paid: Mapped[int] = mapped_column(Integer, default=0, comment="微信支付部分（分）")
    pay_type: Mapped[str] = mapped_column(String(16), default="", comment="支付方式 balance/wechat/mixed")
    transaction_id: Mapped[str] = mapped_column(String(64), default="", comment="微信支付交易号")

    remark: Mapped[str] = mapped_column(String(256), default="", comment="订单备注")

    # 明细只读关系（写入由 order_service 手动管理，避免租户字段被级联置空）
    items: Mapped[list["OrderItem"]] = relationship(
        "OrderItem",
        primaryjoin="Order.id == foreign(OrderItem.order_id)",
        viewonly=True,
        lazy="selectin",
    )

    @staticmethod
    def gen_order_no(tenant_id: int) -> str:
        return f"{tenant_id}-{time.strftime('%Y%m%d%H%M%S')}{secrets.token_hex(4)}"


class OrderItem(TenantBase):
    __tablename__ = "order_item"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True, comment="订单ID")
    product_id: Mapped[int] = mapped_column(Integer, comment="商品ID")
    name: Mapped[str] = mapped_column(String(128), comment="商品名快照")
    price: Mapped[int] = mapped_column(Integer, comment="成交单价快照（分）")
    quantity: Mapped[int] = mapped_column(Integer, comment="数量")
    amount: Mapped[int] = mapped_column(Integer, comment="小计（分）")
