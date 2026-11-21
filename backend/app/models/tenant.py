"""租户与门店配置模型（T1-01 / T1-02 阶段一核心表，随基础架构一并落地）。"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import GlobalBase


class Tenant(GlobalBase):
    """商家租户。平台管理员唯一可管理的实体。"""

    __tablename__ = "tenant"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, comment="商家/门店名称")
    contact_phone: Mapped[str] = mapped_column(String(20), default="", comment="联系电话")
    # 商家独立小程序 / 独立微信支付商户号（T0-07 授权时回填）
    wx_appid: Mapped[str] = mapped_column(String(64), default="", comment="商家小程序 AppID")
    wxpay_mch_id: Mapped[str] = mapped_column(String(32), default="", comment="商家微信支付商户号")
    # 套餐与状态
    package_name: Mapped[str] = mapped_column(String(64), default="", comment="套餐名称")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="开通/关停")


class StoreConfig(GlobalBase):
    """门店配置表。

    说明：文档 §6 要求 is_activity_enable 落在门店配置表并带租户字段；
    此处一店一配置（tenant_id 唯一），为便于平台侧开通时同步创建，
    继承 GlobalBase 并以 tenant_id 作为业务关联列（非 ORM 拦截目标）。
    """

    __tablename__ = "store_config"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(index=True, unique=True, comment="租户ID（一店一配置）")
    # 门店活动总开关：默认关闭（纯点餐模式）
    is_activity_enable: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="门店活动总开关，默认关闭"
    )
    # 阶段七：新人特惠小票标识打印开关（后台可开关）
    print_new_user_tag: Mapped[bool] = mapped_column(Boolean, default=True, comment="新人特惠小票标识")
    # 阶段六：积分过期规则与榜单开关（T6-02）
    points_expire_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="积分过期天数（空=不过期）")
    leaderboard_weekly: Mapped[bool] = mapped_column(Boolean, default=True, comment="周榜开关")
    leaderboard_monthly: Mapped[bool] = mapped_column(Boolean, default=True, comment="月榜开关")
    leaderboard_quarterly: Mapped[bool] = mapped_column(Boolean, default=True, comment="季度榜开关")
    remark: Mapped[str] = mapped_column(Text, default="", comment="备注")
