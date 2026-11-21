"""登录鉴权接口（T0-04）：平台管理员 + 商家店长/服务员。

顾客微信登录在阶段三（T3-01）扩展 code2session 流程。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_context
from app.core.constants import Role
from app.core.exceptions import BizError, ok
from app.core.security import create_token, hash_password, verify_password
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.user import MerchantUser, PlatformAdmin
from app.schemas.auth import ChangePasswordRequest, LoginRequest, LoginResponse
from app.services.operation_log import record_operation

router = APIRouter()


LOGIN_FAIL_KEY = "login:fail:{username}"
LOGIN_FAIL_LIMIT = 5  # 15 分钟内连续失败 5 次 → 锁定 15 分钟（§5.3 安全限流）


async def _login_guard(username: str) -> None:
    """登录失败限流：Redis 计数，超限直接拒绝（Redis 不可用时降级放行）。"""
    from app.core.redis import safe_get

    count = await safe_get(LOGIN_FAIL_KEY.format(username=username))
    if count and int(count) >= LOGIN_FAIL_LIMIT:
        raise BizError(code="TOO_MANY_ATTEMPTS", message="登录失败次数过多，请 15 分钟后再试")


async def _record_login_fail(username: str) -> None:
    from app.core.redis import get_redis

    key = LOGIN_FAIL_KEY.format(username=username)
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 900)  # 15 分钟窗口
    except Exception:  # noqa: BLE001 Redis 不可用降级跳过
        pass


async def _clear_login_fail(username: str) -> None:
    from app.core.redis import safe_delete

    await safe_delete(LOGIN_FAIL_KEY.format(username=username))


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)) -> LoginResponse:
    """账号密码登录。先查商家账号，再查平台管理员。"""
    await _login_guard(body.username)
    # 同名账号可能存在于多个商家（各租户独立），按租户过滤后取其一
    query = select(MerchantUser).where(MerchantUser.username == body.username)
    if body.tenant_id is not None:
        query = query.where(MerchantUser.tenant_id == body.tenant_id)
    user = (await db.execute(query.order_by(MerchantUser.id))).scalars().first()

    if user is not None:
        if not user.is_enabled:
            raise BizError(code="FORBIDDEN", message="账号已停用", http_status=403)
        if body.tenant_id is not None and body.tenant_id != user.tenant_id:
            raise BizError(code="UNAUTHORIZED", message="用户名或密码错误", http_status=401)
        if not verify_password(body.password, user.password_hash):
            await _record_login_fail(body.username)
            raise BizError(code="UNAUTHORIZED", message="用户名或密码错误", http_status=401)
        await _clear_login_fail(body.username)
        token = create_token(user_id=user.id, role=Role(user.role), tenant_id=user.tenant_id)
        # 商家账号登录留痕（T1-04：完整登录与操作日志留存）
        await record_operation(
            db, ctx=TenantContext(user_id=user.id, role=Role(user.role), tenant_id=user.tenant_id),
            action="auth.login", target_type="merchant_user", target_id=user.id,
            detail={"username": user.username, "role": user.role},
            client_ip=request.client.host if request.client else "",
        )
        return LoginResponse(
            token=token, role=user.role, tenant_id=user.tenant_id, real_name=user.real_name
        )

    admin = (
        await db.execute(select(PlatformAdmin).where(PlatformAdmin.username == body.username))
    ).scalar_one_or_none()
    if admin is None or not verify_password(body.password, admin.password_hash):
        await _record_login_fail(body.username)
        raise BizError(code="UNAUTHORIZED", message="用户名或密码错误", http_status=401)
    await _clear_login_fail(body.username)
    token = create_token(user_id=admin.id, role=Role.PLATFORM_ADMIN, tenant_id=None)
    await record_operation(
        db, ctx=TenantContext(user_id=admin.id, role=Role.PLATFORM_ADMIN),
        action="auth.login", target_type="platform_admin", target_id=admin.id,
        client_ip=request.client.host if request.client else "",
    )
    return LoginResponse(token=token, role=Role.PLATFORM_ADMIN.value, real_name=admin.real_name)


@router.get("/me")
async def me(ctx: TenantContext = Depends(get_current_context)) -> dict:
    """当前登录身份（前端刷新后恢复菜单/权限用）。"""
    return ok(data={"user_id": ctx.user_id, "role": ctx.role.value, "tenant_id": ctx.tenant_id})


@router.post("/password")
async def change_password(
    body: ChangePasswordRequest,
    ctx: TenantContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """修改当前账号密码（平台管理员 / 商家账号通用）。"""
    if ctx.role == Role.PLATFORM_ADMIN:
        user = (await db.execute(
            select(PlatformAdmin).where(PlatformAdmin.id == ctx.user_id)
        )).scalar_one()
    else:
        user = (await db.execute(
            select(MerchantUser).where(MerchantUser.id == ctx.user_id)
        )).scalar_one()

    if not verify_password(body.old_password, user.password_hash):
        raise BizError(code="OLD_PASSWORD_WRONG", message="原密码错误")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    return ok(message="密码已修改")
