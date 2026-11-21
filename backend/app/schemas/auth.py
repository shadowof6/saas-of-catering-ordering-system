"""鉴权与账号 Schema。"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    # tenant_code 预留：若同一登录名跨租户，需要租户标识区分（阶段一完善）
    tenant_id: Optional[int] = None


class LoginResponse(BaseModel):
    token: str
    role: str
    tenant_id: Optional[int] = None
    real_name: str = ""


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)
