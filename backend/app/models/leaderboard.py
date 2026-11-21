"""榜单快照（T6-04）：定时任务按需求 §10 定期统计，顾客端读快照展示。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class LeaderboardSnapshot(TenantBase):
    __tablename__ = "leaderboard_snapshot"
    __table_args__ = (
        UniqueConstraint("tenant_id", "period", "period_start", "rank",
                         name="uq_leaderboard_tenant_period_rank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    period: Mapped[str] = mapped_column(String(16), comment="week/month/quarter")
    period_start: Mapped[datetime] = mapped_column(DateTime, comment="周期起始日")
    rank: Mapped[int] = mapped_column(Integer, comment="名次（1 起）")
    member_id: Mapped[int] = mapped_column(Integer, comment="会员ID")
    nickname: Mapped[str] = mapped_column(String(64), default="", comment="昵称快照（不脱敏）")
    gained: Mapped[int] = mapped_column(Integer, default=0, comment="周期内积分净增")
    computed_at: Mapped[datetime] = mapped_column(DateTime, comment="计算时间")
