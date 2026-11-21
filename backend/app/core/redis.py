"""Redis 客户端（T0-05 基础设施）。

用途（需求文档 §10）：
- 签到记录、Token、动态券码、核销会话选定的券类型、门店活动开关状态缓存
"""
from __future__ import annotations

from redis import asyncio as aioredis

from app.core.config import settings

_client: aioredis.Redis = aioredis.from_url(
    settings.REDIS_URL, decode_responses=True, encoding="utf-8"
)


def get_redis() -> aioredis.Redis:
    return _client


async def ping() -> bool:
    """健康检查用。"""
    try:
        return bool(await _client.ping())
    except Exception:
        return False


async def safe_delete(*keys: str) -> None:
    """删除缓存键；Redis 不可用时降级为跳过（缓存仅是优化，不阻断业务）。"""
    try:
        if keys:
            await _client.delete(*keys)
    except Exception:  # noqa: BLE001
        pass


async def safe_get(key: str):
    try:
        return await _client.get(key)
    except Exception:  # noqa: BLE001
        return None
