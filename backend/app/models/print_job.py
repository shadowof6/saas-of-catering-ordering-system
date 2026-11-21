"""后厨打印任务（T2-08）。

需求 §5.4：热敏打印机断网缓存补打；打包订单小票加【打包】标识。
打印机直连由部署侧打印网关完成；本表为打印队列：
- 推送失败/断网 → 保持 pending，由 worker 定时重试（补打）；
- 小票内容在此快照，含【打包】/【新人特惠】标识。
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class PrintJob(TenantBase):
    __tablename__ = "print_job"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True, comment="订单ID")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True, comment="pending/printed/failed")
    retry_count: Mapped[int] = mapped_column(Integer, default=0, comment="重试次数")
    ticket_content: Mapped[str] = mapped_column(Text, default="", comment="小票内容快照（含标识）")
    fail_reason: Mapped[str] = mapped_column(String(256), default="", comment="失败原因")
    printed_by: Mapped[str] = mapped_column(String(64), default="", comment="打印网关标识")
