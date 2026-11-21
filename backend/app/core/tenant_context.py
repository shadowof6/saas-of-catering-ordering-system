"""请求级租户上下文（T0-02 多租户底层框架核心）。

登录鉴权成功后由依赖注入写入，后续：
- ORM 事件自动为所有租户表查询追加 ``tenant_id = 当前租户`` 过滤；
- ORM 事件在插入时自动回填 ``tenant_id``，业务代码无需手动传递。
"""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional

from app.core.constants import Role


@dataclass(frozen=True)
class TenantContext:
    """当前请求的租户上下文。

    tenant_id 为 None 表示平台管理员等跨租户身份（不追加租户过滤）。
    """

    user_id: int
    role: Role
    tenant_id: Optional[int] = None


_tenant_ctx: ContextVar[Optional[TenantContext]] = ContextVar("tenant_ctx", default=None)


def set_tenant_context(ctx: Optional[TenantContext]) -> None:
    _tenant_ctx.set(ctx)


def get_tenant_context() -> Optional[TenantContext]:
    return _tenant_ctx.get()


def current_tenant_id() -> Optional[int]:
    """当前租户 ID；平台管理员返回 None。"""
    ctx = _tenant_ctx.get()
    return ctx.tenant_id if ctx else None
