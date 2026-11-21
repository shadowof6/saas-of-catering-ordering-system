"""安全组件（T0-04 统一鉴权）：密码哈希 + JWT 签发/校验。

密码使用标准库 PBKDF2-HMAC-SHA256，避免 passlib/bcrypt 版本兼容问题。
生产部署必须通过环境变量注入强随机 SECRET_KEY。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any, Dict, Optional

import jwt

from app.core.config import settings
from app.core.constants import Role

# PBKDF2 迭代次数（OWASP 2023 建议 60 万，兼顾移动端登录性能取 26 万）
_PBKDF2_ITERATIONS = 260_000


# ---------- 密码 ----------

def hash_password(plain: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", plain.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(plain: str, hashed: str) -> bool:
    try:
        algo, iterations, salt, digest = hashed.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", plain.encode("utf-8"), salt.encode("utf-8"), int(iterations)
        ).hex()
        return hmac.compare_digest(calc, digest)
    except (ValueError, TypeError):
        return False


# ---------- JWT ----------

def create_token(
    *,
    user_id: int,
    role: Role,
    tenant_id: Optional[int],
    expires_seconds: Optional[int] = None,
) -> str:
    """签发访问令牌。

    payload 约定：sub=用户ID、role=角色、tenant_id=租户（顾客/平台侧可为 None）。
    """
    now = int(time.time())
    payload: Dict[str, Any] = {
        "iss": settings.TOKEN_ISSUER,
        "iat": now,
        "exp": now + (expires_seconds or settings.TOKEN_EXPIRE_SECONDS),
        "sub": str(user_id),
        "role": role.value,
        "tenant_id": tenant_id,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> Dict[str, Any]:
    """校验并解码令牌；无效/过期抛 jwt.PyJWTError。"""
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        issuer=settings.TOKEN_ISSUER,
    )
