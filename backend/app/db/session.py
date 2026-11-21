"""数据库会话与多租户拦截（T0-02 核心实现）。

两道拦截，业务代码零感知：
1. do_orm_execute 事件 —— 所有经 ORM 的 SELECT 自动追加
   ``tenant_id = 当前租户``（with_loader_criteria），跨租户查询在底层被拦截；
2. before_flush 事件 —— INSERT 时 tenant_id 为空则自动回填当前租户，
   防止业务代码漏写导致数据落到错误租户。

平台管理员（tenant_id=None）不追加过滤，可跨租户管理（仅租户管理功能）。
"""
from __future__ import annotations

from typing import AsyncIterator, Optional

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, with_loader_criteria
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.tenant_context import get_tenant_context
from app.db.base import Base, TenantBase

_db_url = settings.DATABASE_URL
_sqlite_memory = _db_url.startswith("sqlite") and ":memory:" in _db_url

_engine_kwargs: dict = {"echo": settings.DB_ECHO}
if not _sqlite_memory:
    # aiomysql 与 pool_pre_ping 不兼容，改用 pool_recycle 防止连接超时断开
    _engine_kwargs["pool_recycle"] = 3600
else:
    # sqlite 内存库需共享单连接，否则建表与查询分属不同库
    _engine_kwargs["poolclass"] = StaticPool

engine: AsyncEngine = create_async_engine(_db_url, **_engine_kwargs)

SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@event.listens_for(Session, "do_orm_execute")
def _filter_by_tenant(execute_state: "Session.ExecutionState") -> None:
    """SELECT 自动租户过滤（T0-02 底层拦截跨租户查询）。"""
    if not execute_state.is_select:
        return
    # 全局查询（如平台管理员管理租户列表）显式传 execution_options={"include_all_tenants": True} 跳过
    if execute_state.execution_options.get("include_all_tenants", False):
        return
    ctx = get_tenant_context()
    if ctx is None or ctx.tenant_id is None:
        return
    tenant_id = ctx.tenant_id  # 在 lambda 外取值，保证可生成缓存键
    execute_state.statement = execute_state.statement.options(
        with_loader_criteria(
            TenantBase,
            lambda cls: cls.tenant_id == tenant_id,  # noqa: B023
            include_aliases=True,
            track_closure_variables=False,
        )
    )


@event.listens_for(Session, "before_flush")
def _fill_tenant_on_insert(session: Session, flush_context, instances) -> None:
    """INSERT 自动回填 tenant_id（T0-03 公共字段规范落地）。"""
    ctx = get_tenant_context()
    for obj in session.new:
        if isinstance(obj, TenantBase) and obj.tenant_id is None:
            if ctx is None or ctx.tenant_id is None:
                raise ValueError(
                    f"{type(obj).__name__} 缺少 tenant_id 且当前请求无租户上下文，拒绝写入"
                )
            obj.tenant_id = ctx.tenant_id


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：请求级会话。"""
    async with SessionLocal() as session:
        yield session
