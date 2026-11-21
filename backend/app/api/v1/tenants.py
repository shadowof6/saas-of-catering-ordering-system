"""租户管理接口（T1-01）：平台管理员专用，无任何商家业务权限。"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import platform_only
from app.core.constants import Role
from app.core.exceptions import BizError, ok
from app.core.security import hash_password
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.db.base import Base
from app.models.tenant import StoreConfig, Tenant
from app.models.user import MerchantUser
from app.schemas.tenant import TenantCreateRequest, TenantOut, TenantUpdateRequest
from app.services.operation_log import record_operation

# 平台侧查询需跳过租户过滤（tenant 表本身不是 TenantBase，这里为习惯性显式声明）
_INCLUDE_ALL = {"include_all_tenants": True}

router = APIRouter(dependencies=[Depends(platform_only)])


@router.get("")
async def list_tenants(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(
        select(Tenant).execution_options(**_INCLUDE_ALL).order_by(Tenant.id.desc())
    )
    tenants: List[Tenant] = list(result.scalars().all())
    return ok(data=[TenantOut.model_validate(t).model_dump() for t in tenants])


@router.post("")
async def create_tenant(
    body: TenantCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(platform_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """开通商家租户：创建租户 + 店长账号 + 默认门店配置（活动开关=关）。"""
    exists = (
        await db.execute(select(Tenant).where(Tenant.name == body.name).execution_options(**_INCLUDE_ALL))
    ).scalar_one_or_none()
    if exists:
        raise BizError(code="TENANT_NAME_EXISTS", message="商家名称已存在")

    tenant = Tenant(
        name=body.name,
        contact_phone=body.contact_phone,
        package_name=body.package_name,
        is_enabled=True,
    )
    db.add(tenant)
    await db.flush()  # 取 tenant.id

    db.add(
        MerchantUser(
            tenant_id=tenant.id,
            username=body.owner_username,
            password_hash=hash_password(body.owner_password),
            real_name="店长",
            role=Role.MERCHANT_OWNER.value,
        )
    )
    # 默认门店配置：门店活动总开关默认关闭（纯点餐模式）
    db.add(StoreConfig(tenant_id=tenant.id, is_activity_enable=False))
    await db.commit()

    await record_operation(
        db, ctx=ctx, action="tenant.create", target_type="tenant", target_id=tenant.id,
        detail={"name": tenant.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data=TenantOut.model_validate(tenant).model_dump(), message="开通成功")


@router.patch("/{tenant_id}")
async def update_tenant(
    tenant_id: int,
    body: TenantUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(platform_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """更新租户（含开通/关停）。"""
    tenant = (
        await db.execute(
            select(Tenant).where(Tenant.id == tenant_id).execution_options(**_INCLUDE_ALL)
        )
    ).scalar_one_or_none()
    if tenant is None:
        raise BizError(code="TENANT_NOT_FOUND", message="租户不存在", http_status=404)

    changes = {}
    for field in ("name", "contact_phone", "package_name"):
        value = getattr(body, field)
        if value is not None:
            setattr(tenant, field, value)
            changes[field] = value
    if body.is_enabled is not None:
        tenant.is_enabled = body.is_enabled
        changes["is_enabled"] = body.is_enabled
    await db.commit()

    await record_operation(
        db, ctx=ctx, action="tenant.update", target_type="tenant", target_id=tenant_id,
        detail=changes, client_ip=request.client.host if request.client else "",
    )
    return ok(data=TenantOut.model_validate(tenant).model_dump())


@router.delete("/{tenant_id}")
async def delete_tenant(
    tenant_id: int,
    request: Request,
    ctx: TenantContext = Depends(platform_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除商家及其全部业务数据（最高危操作，三重保护）。

    保护规则：
    1. 必须先关停（is_enabled=False）才可删除——防止误删营业中商家；
    2. 删除范围 = 该商家名下所有业务表数据（按 tenant_id 逐表清除），
       但 operation_log（审计日志）永久保留（需求 §5.3 永久留存可追溯）；
    3. 全程留痕：删除了哪些表、各多少行，写入平台级日志。
    建议删除前先备份（mysqldump）。
    """
    tenant = (
        await db.execute(
            select(Tenant).where(Tenant.id == tenant_id).execution_options(**_INCLUDE_ALL)
        )
    ).scalar_one_or_none()
    if tenant is None:
        raise BizError(code="TENANT_NOT_FOUND", message="租户不存在", http_status=404)
    if tenant.is_enabled:
        raise BizError(code="TENANT_STILL_ENABLED", message="商家仍在营业中，请先「关停」再删除")

    # 逐表清除该商家的业务数据（operation_log 审计日志永久保留，不删）
    deleted_rows = {}
    for table in Base.metadata.sorted_tables:
        if "tenant_id" in table.columns and table.name != "operation_log":
            result = await db.execute(
                delete(table).where(table.c.tenant_id == tenant_id)
            )
            if result.rowcount:
                deleted_rows[table.name] = result.rowcount
    await db.delete(tenant)
    await db.commit()

    await record_operation(
        db, ctx=ctx, action="tenant.delete", target_type="tenant", target_id=tenant_id,
        detail={"name": tenant.name, "deleted_rows": deleted_rows},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"deleted_rows": deleted_rows}, message=f"商家「{tenant.name}」及其业务数据已彻底删除")


@router.get("/{tenant_id}/store-config")
async def get_store_config(tenant_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    config = (
        await db.execute(
            select(StoreConfig).where(StoreConfig.tenant_id == tenant_id).execution_options(**_INCLUDE_ALL)
        )
    ).scalar_one_or_none()
    if config is None:
        raise BizError(code="CONFIG_NOT_FOUND", message="门店配置不存在", http_status=404)
    return ok(data={"tenant_id": config.tenant_id, "is_activity_enable": config.is_activity_enable})
