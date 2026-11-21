"""短信验证码服务（T3-01 会员注册）。

需求 §5.3：验证码限流。生产对接短信服务商（阿里云/腾讯云）；
开发环境（DEBUG）验证码直接返回给前端联调，不发送真实短信。
"""
from __future__ import annotations

import random

from app.core.config import settings
from app.core.redis import safe_get, get_redis

_INTERVAL_KEY = "sms:interval:{phone}"
_CODE_KEY = "sms:code:{phone}"
_INTERVAL_SECONDS = settings.SMS_CODE_INTERVAL_SECONDS
_CODE_TTL_SECONDS = 300


async def send_code(phone: str) -> dict:
    """发送验证码：同手机号 60 秒内仅可发送 1 次（限流）。"""
    interval_key = _INTERVAL_KEY.format(phone=phone)
    if await safe_get(interval_key):
        raise _RateLimited()

    code = f"{random.randint(100000, 999999)}"
    redis = get_redis()
    try:
        await redis.setex(_CODE_KEY.format(phone=phone), _CODE_TTL_SECONDS, code)
        await redis.setex(interval_key, _INTERVAL_SECONDS, "1")
    except Exception:  # noqa: BLE001 Redis 不可用时降级
        if not settings.DEBUG:
            raise
        # DEBUG 且无 Redis：使用固定验证码，保证生成与校验一致
        code = "123456"

    # TODO(生产)：对接短信服务商发送
    return {"debug_code": code if settings.DEBUG else None}


async def verify_code(phone: str, code: str) -> bool:
    cached = await safe_get(_CODE_KEY.format(phone=phone))
    if cached is None:
        # Redis 不可用 + DEBUG：允许固定码 123456 联调
        return bool(settings.DEBUG and code == "123456")
    return cached == code


class _RateLimited(Exception):
    pass
