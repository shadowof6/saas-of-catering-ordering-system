"""子账号 Schema（T1-04）。"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class AccountCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    real_name: str = Field(default="", max_length=64)
    # 仅允许创建服务员；店长账号通过开通商家时创建（T1-01）
    role: str = Field(default="merchant_staff", pattern="^(merchant_owner|merchant_staff)$")


class AccountUpdateRequest(BaseModel):
    real_name: Optional[str] = Field(default=None, max_length=64)
    is_enabled: Optional[bool] = None
    role: Optional[str] = Field(default=None, pattern="^(merchant_owner|merchant_staff)$")


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class AccountOut(BaseModel):
    id: int
    username: str
    real_name: str
    role: str
    is_enabled: bool

    class Config:
        from_attributes = True
