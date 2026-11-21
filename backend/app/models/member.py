"""会员模型（阶段二仅余额/身份骨架，注册流程在阶段三 T3-01 实现）。

需求 §6：会员余额底层区分本金/赠送，前端统一合并展示。
金额一律整数「分」。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class Member(TenantBase):
    """会员。阶段三扩展：微信 openid、手机号、register_time（新人福利判定）等。"""

    __tablename__ = "member"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_member_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    nickname: Mapped[str] = mapped_column(String(64), default="", comment="昵称")
    phone: Mapped[str] = mapped_column(String(20), default="", comment="手机号")
    openid: Mapped[str] = mapped_column(String(64), default="", index=True, comment="微信openid")
    level_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="会员等级ID")
    # 余额：底层分账，前端合并展示 balance_principal + balance_bonus
    balance_principal: Mapped[int] = mapped_column(Integer, default=0, comment="余额-本金（分）")
    balance_bonus: Mapped[int] = mapped_column(Integer, default=0, comment="余额-赠送（分）")
    points: Mapped[int] = mapped_column(Integer, default=0, comment="积分（阶段六启用）")
    register_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None, comment="注册时间（阶段三写入）")
