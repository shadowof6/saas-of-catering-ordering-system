"""坐席模型（T2-03 堂食坐席 / 阶段四活动区坐席）。

需求 §4.1.8：分组仅针对活动区，堂食坐席无分组（group_id 为空）；
堂食坐席仅用于点餐，无签到能力（签到校验在阶段四按 group_id 判断）。
"""
from __future__ import annotations

import secrets

from sqlalchemy import Boolean, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


def gen_seat_token() -> str:
    return secrets.token_hex(16)  # 32 位十六进制，动态坐席码核心


class Seat(TenantBase):
    """坐席：堂食坐席（group_id=NULL）与活动区坐席（group_id=分组ID，阶段四）。"""

    __tablename__ = "seat"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "seq", name="uq_seat_tenant_kind_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), default="dining", comment="dining 堂食 / activity 活动区（编号各自独立）")
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="商家内展示编号（堂食/活动区各自从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="坐席名称/桌号")
    token: Mapped[str] = mapped_column(String(64), unique=True, default=gen_seat_token, comment="坐席码令牌（二维码内容核心）")
    group_id: Mapped[int] = mapped_column(Integer, nullable=True, default=None, comment="活动分组ID（堂食坐席为空）")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="启用状态")
