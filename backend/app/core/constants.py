"""全局常量：角色、身份类型等（T0-04 统一鉴权体系）。
"""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    """系统四类身份（需求文档 §7 系统权限体系）。"""

    # SaaS 平台管理员：仅租户管理，无任何商家业务权限
    PLATFORM_ADMIN = "platform_admin"
    # 商家店长：本租户全业务权限
    MERCHANT_OWNER = "merchant_owner"
    # 商家服务员/主持人：仅核销相关权限（选券类型、查签到、核销、手发积分）
    MERCHANT_STAFF = "merchant_staff"
    # 顾客：仅个人数据查看
    CUSTOMER = "customer"


# 平台侧账号（Web 后台登录）
PLATFORM_ROLES = {Role.PLATFORM_ADMIN}
# 商家侧账号（商家 Web 后台 / 核销小程序登录）
MERCHANT_ROLES = {Role.MERCHANT_OWNER, Role.MERCHANT_STAFF}


class Status(str, Enum):
    ENABLED = "enabled"
    DISABLED = "disabled"
