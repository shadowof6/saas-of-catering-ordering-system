"""FastAPI 依赖：鉴权、角色控制、审计日志（T0-04 / T0-06）。

用法示例：
    @router.get("/store/config", dependencies=[require_roles(Role.MERCHANT_OWNER)])
    async def get_config(db: AsyncSession = Depends(get_db),
                         ctx: TenantContext = Depends(get_current_context)):
        ...
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

import jwt as pyjwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Role
from app.core.exceptions import BizError
from app.core.security import decode_token
from app.core.tenant_context import TenantContext, set_tenant_context
from app.db.session import get_db
from app.models.user import MerchantUser, PlatformAdmin

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_context(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """解析 Bearer Token -> 校验账号仍有效 -> 写入请求级租户上下文。

    商家账号实时校验启用状态（关停子账号立即生效）。
    """
    if credentials is None:
        raise BizError(code="UNAUTHORIZED", message="未登录", http_status=401)
    try:
        payload = decode_token(credentials.credentials)
    except pyjwt.PyJWTError:
        raise BizError(code="UNAUTHORIZED", message="登录已过期，请重新登录", http_status=401)

    role = Role(payload["role"])
    user_id = int(payload["sub"])
    tenant_id: Optional[int] = payload.get("tenant_id")

    if role == Role.PLATFORM_ADMIN:
        result = await db.execute(select(PlatformAdmin).where(PlatformAdmin.id == user_id))
        if result.scalar_one_or_none() is None:
            raise BizError(code="UNAUTHORIZED", message="账号不存在", http_status=401)
        tenant_id = None
    elif role == Role.CUSTOMER:
        # 顾客 token：校验会员存在且归属租户（T3-01）
        from app.models.member import Member

        result = await db.execute(select(Member).where(Member.id == user_id))
        member = result.scalar_one_or_none()
        if member is None:
            raise BizError(code="UNAUTHORIZED", message="登录已失效，请重新登录", http_status=401)
        if tenant_id != member.tenant_id:
            raise BizError(code="UNAUTHORIZED", message="登录已失效，请重新登录", http_status=401)
    elif role in (Role.MERCHANT_OWNER, Role.MERCHANT_STAFF):
        # 商家账号：tenant_id 必须与账号归属一致，防止伪造 token 越权（T8-01 防越权）
        result = await db.execute(
            select(MerchantUser).where(MerchantUser.id == user_id)
        )
        user = result.scalar_one_or_none()
        if user is None or not user.is_enabled:
            raise BizError(code="FORBIDDEN", message="账号不可用", http_status=403)
        if tenant_id != user.tenant_id:
            raise BizError(code="FORBIDDEN", message="账号不可用", http_status=403)
    # Role.CUSTOMER 的 token 校验在顾客小程序接口（阶段三）扩展微信 session 校验

    ctx = TenantContext(user_id=user_id, role=role, tenant_id=tenant_id)
    set_tenant_context(ctx)
    return ctx


def require_roles(*roles: Role) -> Callable:
    """角色白名单依赖工厂。"""

    async def _dependency(ctx: TenantContext = Depends(get_current_context)) -> TenantContext:
        if ctx.role not in roles:
            raise BizError(code="FORBIDDEN", message="无权限执行该操作", http_status=403)
        return ctx

    return _dependency


def require_tenant_role(*roles: Role) -> Callable:
    """角色白名单 + 必须携带租户上下文（商家业务接口统一使用）。"""

    async def _dependency(ctx: TenantContext = Depends(get_current_context)) -> TenantContext:
        if ctx.tenant_id is None:
            raise BizError(code="FORBIDDEN", message="该接口仅限商家账号访问", http_status=403)
        if ctx.role not in roles:
            raise BizError(code="FORBIDDEN", message="无权限执行该操作", http_status=403)
        return ctx

    return _dependency


# 常用组合
owner_only = require_tenant_role(Role.MERCHANT_OWNER)
owner_or_staff = require_tenant_role(Role.MERCHANT_OWNER, Role.MERCHANT_STAFF)
platform_only = require_roles(Role.PLATFORM_ADMIN)
