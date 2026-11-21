"""ARQ 异步任务与定时任务（T0-05 消息队列 + 定时任务）。

启动 worker：``arq app.workers.settings.WorkerSettings``
定时任务按需求 §10：
- 打印补打（T2-08，每分钟）
- 券过期（阶段四启用）
- 榜单统计 / 积分过期（阶段六启用）
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from arq import cron

from app.core.config import settings

logger = logging.getLogger("worker")


async def demo_task(ctx: Dict[str, Any], *, payload: str) -> str:
    """示例任务：验证队列链路。"""
    return f"processed: {payload}"


async def coupon_expire_job(ctx: Dict[str, Any]) -> None:
    """T4-06 券过期扫描：未使用且已过有效期 -> expired（彻底失效，禁止核销）。"""
    from datetime import datetime

    from sqlalchemy import select, update

    from app.db.session import SessionLocal
    from app.models.activity import Coupon

    async with SessionLocal() as db:
        result = await db.execute(
            update(Coupon)
            .where(
                Coupon.status == "unused",
                Coupon.expire_time.isnot(None),
                Coupon.expire_time < datetime.now(),
            )
            .values(status="expired")
        )
        await db.commit()
        if result.rowcount:
            logger.info("券过期 %s 张", result.rowcount)


async def leaderboard_job(ctx: Dict[str, Any]) -> None:
    """T6-04 周/月/季度榜单统计（需求 §10 定时任务）：按租户开关计算快照。

    顾客端 /shop/leaderboard 优先读最新快照；快照缺失时回退实时计算。
    """
    from datetime import datetime, timedelta

    from sqlalchemy import func, select

    from app.db.session import SessionLocal
    from app.models.leaderboard import LeaderboardSnapshot
    from app.models.member import Member
    from app.models.member_ext import PointsFlow
    from app.models.tenant import StoreConfig, Tenant

    def period_start(now: datetime, period: str) -> datetime:
        if period == "week":
            return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        if period == "month":
            return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        qm = 3 * ((now.month - 1) // 3) + 1
        return now.replace(month=qm, day=1, hour=0, minute=0, second=0, microsecond=0)

    async with SessionLocal() as db:
        tenants = (await db.execute(select(Tenant).where(Tenant.is_enabled.is_(True)))).scalars().all()
        now = datetime.now()
        for tenant in tenants:
            config = (
                await db.execute(select(StoreConfig).where(StoreConfig.tenant_id == tenant.id))
            ).scalar_one_or_none()
            for period, enabled in (
                ("week", config.leaderboard_weekly if config else True),
                ("month", config.leaderboard_monthly if config else True),
                ("quarter", config.leaderboard_quarterly if config else True),
            ):
                if not enabled:
                    continue
                start = period_start(now, period)
                old = (
                    await db.execute(
                        select(LeaderboardSnapshot).where(
                            LeaderboardSnapshot.tenant_id == tenant.id,
                            LeaderboardSnapshot.period == period,
                            LeaderboardSnapshot.period_start == start,
                        )
                    )
                ).scalars().all()
                for row in old:
                    await db.delete(row)
                await db.flush()

                rows = (
                    await db.execute(
                        select(PointsFlow.member_id, func.sum(PointsFlow.delta).label("gained"))
                        .join(Member, Member.id == PointsFlow.member_id)
                        .where(PointsFlow.tenant_id == tenant.id, PointsFlow.create_time >= start)
                        .group_by(PointsFlow.member_id)
                        .order_by(func.sum(PointsFlow.delta).desc())
                        .limit(50)
                    )
                ).all()
                for rank, (mid, gained) in enumerate(rows, start=1):
                    m = await db.get(Member, mid)
                    db.add(LeaderboardSnapshot(
                        tenant_id=tenant.id, period=period, period_start=start,
                        rank=rank, member_id=mid,
                        nickname=m.nickname if m else str(mid),
                        gained=int(gained), computed_at=now,
                    ))
        await db.commit()
        logger.info("榜单快照统计完成")


async def points_expire_job(ctx: Dict[str, Any]) -> None:
    """T6-02 积分过期：按各商家配置的过期天数，将超出期限的积分扣减并留「过期扣减」流水。

    实现口径：逐会员找到其最早一笔流水时间，超期部分 = 当前积分 - 未过期部分。
    简化实现：扫描开启规则的租户，将「过期时点前的累计净增」清零（留审计流水）。
    """
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.core.constants import Role
    from app.db.session import SessionLocal
    from app.models.member import Member
    from app.models.member_ext import PointsFlow
    from app.models.tenant import StoreConfig
    from app.services.points_service import record_points

    async with SessionLocal() as db:
        configs = (
            await db.execute(
                select(StoreConfig).where(StoreConfig.points_expire_days.isnot(None))
            )
        ).scalars().all()
        for config in configs:
            cutoff = datetime.now() - timedelta(days=config.points_expire_days)
            members = (
                await db.execute(select(Member).where(Member.tenant_id == config.tenant_id))
            ).scalars().all()
            for member in members:
                flows = (
                    await db.execute(
                        select(PointsFlow).where(
                            PointsFlow.member_id == member.id,
                            PointsFlow.create_time >= cutoff,
                        )
                    )
                ).scalars().all()
                recent_net = sum(f.delta for f in flows)
                # 超期部分 = 当前总积分 - 期限内净增；为正则过期扣减
                expired = member.points - recent_net
                if expired > 0:
                    await record_points(
                        db, member=member, delta=-expired, scene="manual_deduct",
                        remark=f"积分过期扣减（{config.points_expire_days} 天规则）", operator_id=None,
                    )
                    logger.info("租户 %s 会员 %s 过期积分 %s 已扣减", config.tenant_id, member.id, expired)


async def print_retry_job(ctx: Dict[str, Any]) -> None:
    """T2-08 断网缓存补打：扫描 pending 打印任务，重试超限标记 failed（待人工补打）。"""
    from sqlalchemy import select, update

    from app.db.session import SessionLocal
    from app.models.print_job import PrintJob

    async with SessionLocal() as db:
        # 重试超限 -> failed（打印网关恢复后人工补打）
        result = await db.execute(
            update(PrintJob)
            .where(PrintJob.status == "pending", PrintJob.retry_count >= 5)
            .values(status="failed", fail_reason="重试超限，请检查打印网关后手动补打")
        )
        # 其余 pending 累计重试次数（网关推送成功会回调置 printed）
        pending = (
            await db.execute(select(PrintJob).where(PrintJob.status == "pending"))
        ).scalars().all()
        for job in pending:
            job.retry_count += 1
        await db.commit()
        if result.rowcount:
            logger.warning("打印任务重试超限 %s 条，已标记 failed", result.rowcount)


def _redis_settings():
    from arq.connections import RedisSettings

    return RedisSettings.from_dsn(settings.REDIS_URL)


class WorkerSettings:
    functions = [demo_task]
    cron_jobs = [
        cron(print_retry_job, minute=0, run_at_startup=False, unique=True),  # 每小时；网关对接后调频
        cron(coupon_expire_job, minute=5, run_at_startup=True, unique=True),  # 每小时扫描券过期
        cron(points_expire_job, minute=30, run_at_startup=False, unique=True),  # 每小时扫描积分过期（T6-02）
        cron(leaderboard_job, minute=45, run_at_startup=False, unique=True),  # 每小时榜单快照统计（T6-04）
        # cron(leaderboard_job, ...),             # 阶段六启用
    ]
    redis_settings = _redis_settings()
    max_jobs = 10
    job_timeout = 60


def _redis_settings():
    from arq.connections import RedisSettings

    return RedisSettings.from_dsn(settings.REDIS_URL)
