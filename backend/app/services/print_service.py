"""后厨打印服务（T2-08）。

需求 §5.4：
- 订单推送后厨打印；打包订单小票增加【打包】标识；
- 新人福利商品订单小票可打印「新人特惠」标识（商家后台可开关，阶段七）；
- 热敏打印机断网缓存补打：打印任务入队，失败保持 pending 由 worker 重试。

打印机对接：部署侧打印网关轮询本表 pending 任务；本服务负责生成小票
内容快照与队列管理。ESC/POS 指令转换由网关负责。
"""
from __future__ import annotations

import time
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderItem
from app.models.print_job import PrintJob
from app.models.seat import Seat


def build_ticket(order: Order, items: List[OrderItem], seat_name: str = "") -> str:
    """生成小票文本快照（含堂食/打包/新人特惠标识）。"""
    lines = [
        f"** {order.order_no} **",
        f"订单类型: {'【打包】' if order.order_type == 'takeaway' else '【堂食】'}",
    ]
    if seat_name:
        lines.append(f"桌位: {seat_name}")
    lines.append("-" * 24)
    for item in items:
        lines.append(f"{item.name} x{item.quantity}  ¥{item.amount / 100:.2f}")
        if getattr(item, "is_new_user_gift", False):
            lines.append("  [新人特惠]")
    lines.append("-" * 24)
    lines.append(f"合计: ¥{order.total_amount / 100:.2f}")
    if order.balance_paid:
        lines.append(f"余额支付: ¥{order.balance_paid / 100:.2f}")
    if order.wechat_paid:
        lines.append(f"微信支付: ¥{order.wechat_paid / 100:.2f}")
    if order.remark:
        lines.append(f"备注: {order.remark}")
    lines.append(time.strftime("%Y-%m-%d %H:%M:%S"))
    return "\n".join(lines)


async def enqueue_print(db: AsyncSession, order: Order) -> PrintJob:
    """订单推送后厨：生成打印任务（断网时保持 pending，由 worker 补打）。"""
    items = (
        await db.execute(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        )
    ).scalars().all()

    # T7-06：新人特惠标识（商家后台可开关）——按购买记录判定本单是否含新人价商品
    new_user_goods_ids = set()
    from app.models.new_user import MemberNewUserPurchase
    from app.models.tenant import StoreConfig

    purchases = (
        await db.execute(
            select(MemberNewUserPurchase.goods_id).where(
                MemberNewUserPurchase.order_id == order.id
            )
        )
    ).scalars().all()
    if purchases:
        config = (
            await db.execute(
                select(StoreConfig).where(StoreConfig.tenant_id == order.tenant_id)
            )
        ).scalar_one_or_none()
        if config is None or config.print_new_user_tag:
            new_user_goods_ids = set(purchases)
    for item in items:
        item.is_new_user_gift = item.product_id in new_user_goods_ids  # build_ticket 读取

    seat_name = ""
    if order.seat_id:
        seat = (await db.execute(select(Seat).where(Seat.id == order.seat_id))).scalar_one_or_none()
        seat_name = seat.name if seat else ""

    job = PrintJob(
        tenant_id=order.tenant_id,
        order_id=order.id,
        ticket_content=build_ticket(order, items, seat_name),
        status="pending",
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    # 打印网关推送：部署侧轮询 pending 任务下发；本处不阻塞
    return job


async def mark_printed(db: AsyncSession, job: PrintJob, gateway: str = "") -> None:
    job.status = "printed"
    job.printed_by = gateway
    await db.commit()


async def retry_pending_jobs(db: AsyncSession, tenant_id: int, max_retry: int = 5) -> int:
    """断网补打：扫描 pending 任务重试（worker 定时任务调用）。"""
    jobs = (
        await db.execute(
            select(PrintJob).where(
                PrintJob.tenant_id == tenant_id,
                PrintJob.status == "pending",
                PrintJob.retry_count < max_retry,
            )
        )
    ).scalars().all()
    count = 0
    for job in jobs:
        job.retry_count += 1
        # 网关推送成功则 mark_printed；此处仅累计重试次数，推送由网关回调确认
        count += 1
    await db.commit()
    return count
