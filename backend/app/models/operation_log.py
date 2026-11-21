"""操作日志模型（T0-06 操作日志框架）。

需求 §5.3：所有积分、核销、分组、期初数据、新人福利商品、券类型、券模板、
门店活动开关操作日志永久留存可追溯。
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import GlobalBase


class OperationLog(GlobalBase):
    """操作留痕。tenant_id 为可空：平台侧操作（如开通/关停租户）也为 NULL。

    写入走 app/services/operation_log.py，业务代码通过 AuditLog 依赖自动记录。
    """

    __tablename__ = "operation_log"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, comment="租户ID（平台操作为空）")
    operator_id: Mapped[Optional[int]] = mapped_column(Integer, comment="操作人ID")
    operator_name: Mapped[str] = mapped_column(String(64), default="", comment="操作人")
    role: Mapped[str] = mapped_column(String(32), default="", comment="操作人角色")
    action: Mapped[str] = mapped_column(String(64), index=True, comment="动作标识，如 store.switch_activity")
    target_type: Mapped[str] = mapped_column(String(64), default="", comment="对象类型")
    target_id: Mapped[str] = mapped_column(String(64), default="", comment="对象ID")
    detail: Mapped[str] = mapped_column(Text, default="", comment="变更详情（JSON）")
    client_ip: Mapped[str] = mapped_column(String(64), default="", comment="来源IP")
