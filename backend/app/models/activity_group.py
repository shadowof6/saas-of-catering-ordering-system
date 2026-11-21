"""活动分组模型（T4-01）。

需求 §4.1.8：分组仅针对活动区，堂食坐席无分组；
分组下存在坐席时禁止删除。
"""
from __future__ import annotations

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import Status
from app.db.base import TenantBase


class ActivityGroup(TenantBase):
    """活动分组：适配多活动/多主持人独立管理签到与核销。"""

    __tablename__ = "activity_group"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_activity_group_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="分组名称，如「主舞台组」「卡座区组」")
    sort: Mapped[int] = mapped_column(Integer, default=0, comment="排序（小在前）")
    status: Mapped[str] = mapped_column(String(16), default=Status.ENABLED.value, comment="enabled/disabled")
