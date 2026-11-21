"""租户管理 Schema（T1-01 / T1-02）。"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    contact_phone: str = Field(default="", max_length=20)
    package_name: str = Field(default="", max_length=64)
    # 开通时同时创建店长账号
    owner_username: str = Field(min_length=1, max_length=64)
    owner_password: str = Field(min_length=8, max_length=128)


class TenantUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=128)
    contact_phone: Optional[str] = Field(default=None, max_length=20)
    package_name: Optional[str] = Field(default=None, max_length=64)
    is_enabled: Optional[bool] = None


class TenantOut(BaseModel):
    id: int
    name: str
    contact_phone: str
    package_name: str
    is_enabled: bool
    wx_appid: str

    class Config:
        from_attributes = True


class StoreConfigOut(BaseModel):
    is_activity_enable: bool
    print_new_user_tag: bool
    points_expire_days: Optional[int] = None
    leaderboard_weekly: bool = True
    leaderboard_monthly: bool = True
    leaderboard_quarterly: bool = True

    class Config:
        from_attributes = True


class StoreConfigUpdateRequest(BaseModel):
    is_activity_enable: Optional[bool] = None
    print_new_user_tag: Optional[bool] = None
    points_expire_days: Optional[int] = Field(default=None, ge=1, le=3650)
    leaderboard_weekly: Optional[bool] = None
    leaderboard_monthly: Optional[bool] = None
    leaderboard_quarterly: Optional[bool] = None
