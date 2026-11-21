"""新人福利商品购买记录（T7-03）。

需求 §6：会员新人福利购买记录表（tenant_id, member_id, goods_id, order_id, buy_time），
用于资格判断；每个会员对每个新人福利商品仅限购买一次；退款不返还资格（记录保留）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class MemberNewUserPurchase(TenantBase):
    __tablename__ = "member_new_user_purchase"
    __table_args__ = (
        UniqueConstraint("tenant_id", "member_id", "goods_id", name="uq_new_user_buy_once"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True, comment="会员ID")
    goods_id: Mapped[int] = mapped_column(Integer, index=True, comment="新人福利商品ID")
    order_id: Mapped[int] = mapped_column(Integer, comment="购买订单ID")
    buy_time: Mapped[datetime] = mapped_column(DateTime, comment="购买时间")
