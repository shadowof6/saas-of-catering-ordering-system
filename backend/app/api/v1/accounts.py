"""子账号权限管理接口（T1-04）：商家店长专用。

权限模型（需求 §4.1.9 / §7）：
- 店长：全业务权限（本接口的管理者）；
- 服务员：仅选择核销券类型、查看签到、核销券、手动发积分（核销小程序），
  无商品、价格、券类型/模板配置、系统配置权限——由各接口的
  require_tenant_role 角色白名单强制，服务员调用配置类接口一律 403。

约束：
- 服务员账号不能自我提权为店长后关停他人等（关停/改密仅店长可操作）；
- 店长不能关停/删除自己的账号（防锁死）；
- 全部操作留痕。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.constants import Role
from app.core.exceptions import BizError, ok
from app.core.security import hash_password
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.user import MerchantUser
from app.schemas.account import (
    AccountCreateRequest,
    AccountOut,
    AccountUpdateRequest,
    PasswordResetRequest,
)
from app.services.operation_log import record_operation
from app.services.seq_service import next_seq

router = APIRouter(dependencies=[Depends(owner_only)])


async def _get_tenant_account(db: AsyncSession, tenant_id: int, account_id: int) -> MerchantUser:
    user = (
        await db.execute(
            select(MerchantUser).where(
                MerchantUser.id == account_id, MerchantUser.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if user is None:
        # 模糊化：不暴露「他租户存在此账号」，统一按不存在处理（防租户探测）
        raise BizError(code="ACCOUNT_NOT_FOUND", message="账号不存在", http_status=404)
    return user


@router.get("")
async def list_accounts(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    users = (
        await db.execute(
            select(MerchantUser)
            .where(MerchantUser.tenant_id == ctx.tenant_id)
            .order_by(MerchantUser.id)
        )
    ).scalars().all()
    return ok(data=[
        {**AccountOut.model_validate(u).model_dump(), "seq": u.seq or 0}
        for u in users
    ])


@router.post("")
async def create_account(
    body: AccountCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    exists = (
        await db.execute(
            select(MerchantUser).where(
                MerchantUser.tenant_id == ctx.tenant_id,
                MerchantUser.username == body.username,
            )
        )
    ).scalar_one_or_none()
    if exists:
        raise BizError(code="USERNAME_EXISTS", message="该用户名已存在")

    user = MerchantUser(
        tenant_id=ctx.tenant_id,
        seq=await next_seq(db, MerchantUser, ctx.tenant_id),
        username=body.username,
        password_hash=hash_password(body.password),
        real_name=body.real_name or body.username,
        role=body.role,
        is_enabled=True,
    )
    db.add(user)
    await db.commit()

    await record_operation(
        db, ctx=ctx, action="account.create", target_type="merchant_user", target_id=user.id,
        detail={"username": user.username, "role": user.role},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={**AccountOut.model_validate(user).model_dump(), "seq": user.seq or 0}, message="创建成功")


@router.patch("/{account_id}")
async def update_account(
    account_id: int,
    body: AccountUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await _get_tenant_account(db, ctx.tenant_id, account_id)

    changes = {}
    if body.real_name is not None:
        changes["real_name"] = {"from": user.real_name, "to": body.real_name}
        user.real_name = body.real_name
    if body.role is not None and body.role != user.role:
        if user.id == ctx.user_id:
            raise BizError(code="CANNOT_MODIFY_SELF_ROLE", message="不能修改自己的角色")
        changes["role"] = {"from": user.role, "to": body.role}
        user.role = body.role
    if body.is_enabled is not None and body.is_enabled != user.is_enabled:
        if user.id == ctx.user_id:
            raise BizError(code="CANNOT_DISABLE_SELF", message="不能停用自己的账号")
        changes["is_enabled"] = {"from": user.is_enabled, "to": body.is_enabled}
        user.is_enabled = body.is_enabled
    await db.commit()

    if changes:
        await record_operation(
            db, ctx=ctx, action="account.update", target_type="merchant_user", target_id=user.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    return ok(data=AccountOut.model_validate(user).model_dump())


@router.post("/{account_id}/reset-password")
async def reset_password(
    account_id: int,
    body: PasswordResetRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """店长重置子账号密码（含店长间重置；操作留痕，不记明文）。"""
    user = await _get_tenant_account(db, ctx.tenant_id, account_id)
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="account.reset_password", target_type="merchant_user", target_id=user.id,
        detail={"username": user.username},
        client_ip=request.client.host if request.client else "",
    )
    return ok(message="密码已重置")
