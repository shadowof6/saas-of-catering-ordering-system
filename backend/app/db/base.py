"""ORM 基类与公共字段规范（T0-02 / T0-03）。

约定（需求文档 §6 数据模型核心约束）：
- 所有业务表继承 TenantBase，强制携带 tenant_id / create_time / update_time；
- 平台级表（租户表、平台管理员等）继承 GlobalBase，仅带时间字段。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """全局声明基类。"""


class TimestampMixin:
    """公共时间字段：create_time / update_time（数据库侧自动维护）。"""

    create_time: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False, comment="创建时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(),
        nullable=False, comment="更新时间"
    )


class TenantMixin(TimestampMixin):
    """租户隔离字段。tenant_id 需建索引，所有租户表查询由 ORM 事件自动过滤。"""

    tenant_id: Mapped[int] = mapped_column(
        Integer, index=True, nullable=False, comment="租户ID（隔离键）"
    )


class GlobalBase(TimestampMixin, Base):
    """平台级表基类（无租户字段）：租户表、平台管理员、操作日志等。"""

    __abstract__ = True


class TenantBase(TenantMixin, Base):
    """租户业务表基类：所有商家业务数据必须继承此类。"""

    __abstract__ = True

