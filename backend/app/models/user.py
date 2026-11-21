"""平台侧 / 商家侧账号模型（T0-04 统一鉴权 / T1-04 子账号权限管理）。"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import Role
from app.db.base import GlobalBase, TenantBase


class PlatformAdmin(GlobalBase):
    """SaaS 平台管理员：仅租户管理权限，无商家业务权限。"""

    __tablename__ = "platform_admin"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, comment="登录名")
    password_hash: Mapped[str] = mapped_column(String(256), comment="密码哈希")
    real_name: Mapped[str] = mapped_column(String(64), default="", comment="姓名")


class MerchantUser(TenantBase):
    """商家侧账号：店长（owner）/ 服务员（staff）。

    权限隔离（需求 §4.1.9 / §7）：
    - owner：全业务权限；
    - staff：仅选择核销券类型、查看签到、核销券、手动发积分。
    """

    __tablename__ = "merchant_user"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    username: Mapped[str] = mapped_column(String(64), comment="登录名（租户内唯一）")
    password_hash: Mapped[str] = mapped_column(String(256), comment="密码哈希")
    real_name: Mapped[str] = mapped_column(String(64), default="", comment="姓名")
    # owner / staff（存储 Role 枚举值）
    role: Mapped[str] = mapped_column(String(32), default=Role.MERCHANT_STAFF.value, comment="角色")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="启用状态")

    __table_args__ = (
        # 同一租户内用户名唯一
        UniqueConstraint("tenant_id", "username", name="uq_merchant_user_tenant_username"),
        UniqueConstraint("tenant_id", "seq", name="uq_merchant_user_tenant_seq2"),
    )
