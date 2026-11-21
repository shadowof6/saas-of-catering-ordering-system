"""门店基础参数接口（T1-02 / T1-03）：商家店长专用。

- GET  /store/config        读门店配置（活动开关状态，读 Redis 缓存优先）
- PUT  /store/config        改门店配置（活动开关等），强制留痕
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.redis import safe_delete, safe_get
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.tenant import StoreConfig
from app.schemas.tenant import StoreConfigOut, StoreConfigUpdateRequest
from app.services.operation_log import record_operation

router = APIRouter(dependencies=[Depends(owner_only)])

_ACTIVITY_SWITCH_CACHE_KEY = "store:activity_switch:{tenant_id}"
_CACHE_TTL_SECONDS = 300


@router.get("/config")
async def get_config(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    config = await _load_config(db, ctx.tenant_id)
    return ok(data=StoreConfigOut.model_validate(config).model_dump())


@router.get("/activity-switch")
async def get_activity_switch(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """顾客端/核销端高频读取开关状态：Redis 缓存优先，未命中回落数据库（T1-03）。"""
    key = _ACTIVITY_SWITCH_CACHE_KEY.format(tenant_id=ctx.tenant_id)
    cached = await safe_get(key)
    if cached is not None:
        return ok(data={"is_activity_enable": cached == "1"})
    config = await _load_config(db, ctx.tenant_id)
    return ok(data={"is_activity_enable": config.is_activity_enable})


@router.put("/config")
async def update_config(
    body: StoreConfigUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """修改门店配置。开关变更必须留痕（操作人、时间、变更前后值）。"""
    config = await _load_config(db, ctx.tenant_id)
    changes = {}
    if body.is_activity_enable is not None and body.is_activity_enable != config.is_activity_enable:
        changes["is_activity_enable"] = {"from": config.is_activity_enable, "to": body.is_activity_enable}
        config.is_activity_enable = body.is_activity_enable
    if body.print_new_user_tag is not None and body.print_new_user_tag != config.print_new_user_tag:
        changes["print_new_user_tag"] = {"from": config.print_new_user_tag, "to": body.print_new_user_tag}
        config.print_new_user_tag = body.print_new_user_tag
    for field in ("points_expire_days", "leaderboard_weekly", "leaderboard_monthly", "leaderboard_quarterly"):
        value = getattr(body, field)
        if value is not None and value != getattr(config, field):
            changes[field] = {"from": getattr(config, field), "to": value}
            setattr(config, field, value)

    if changes:
        await db.commit()
        # 开关状态缓存同步失效（Redis 不可用时跳过）
        await safe_delete(_ACTIVITY_SWITCH_CACHE_KEY.format(tenant_id=ctx.tenant_id))
        # 留痕：操作人 / 时间 / 前后值（需求 §4.1.0）
        await record_operation(
            db, ctx=ctx, action="store.switch_activity" if "is_activity_enable" in changes else "store.update_config",
            target_type="store_config", target_id=config.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    return ok(data=StoreConfigOut.model_validate(config).model_dump(), message="已保存")


async def _load_config(db: AsyncSession, tenant_id) -> StoreConfig:
    config = (
        await db.execute(select(StoreConfig).where(StoreConfig.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if config is None:
        raise BizError(code="CONFIG_NOT_FOUND", message="门店配置不存在", http_status=404)
    return config
