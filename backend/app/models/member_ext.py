"""会员体系扩展模型（阶段三：T3-01 ~ T3-04 + T6-01 积分流水基础）。"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase


class MemberLevel(TenantBase):
    """会员等级（T3-02）：商家自定义。"""

    __tablename__ = "member_level"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_member_level_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="等级名称")
    sort: Mapped[int] = mapped_column(Integer, default=0, comment="排序")


class RechargePackage(TenantBase):
    """储值套餐（T3-03）：支付 price 元得 balance（本金）+ 赠 bonus。"""

    __tablename__ = "recharge_package"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_recharge_package_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="套餐名称，如「充100送20」")
    price: Mapped[int] = mapped_column(Integer, comment="实付金额（分）")
    bonus: Mapped[int] = mapped_column(Integer, default=0, comment="赠送金额（分）")
    is_enabled: Mapped[bool] = mapped_column(default=True)


class PointsFlow(TenantBase):
    """积分流水（T6-01 基础）：积分 100% 人工操作，无任何自动发放。

    scene 区分：manual_grant 手动发放 / manual_deduct 手动扣减 / initial_migration 期初迁移
    """

    __tablename__ = "points_flow"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True, comment="会员ID")
    delta: Mapped[int] = mapped_column(Integer, comment="变动值（正增负减）")
    balance_after: Mapped[int] = mapped_column(Integer, default=0, comment="变动后积分余额")
    scene: Mapped[str] = mapped_column(String(32), comment="manual_grant/manual_deduct/initial_migration")
    remark: Mapped[str] = mapped_column(String(256), default="", comment="备注（手动操作必填日志）")
    operator_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="操作人（后台人工操作时）")


class InitialPoints(TenantBase):
    """期初积分迁移（T3-04）：手机号唯一，会员绑定手机号后自动认领。

    需求 §4.1.6：按【手机号为唯一依据】录入，未注册会员暂存；
    会员使用对应手机号注册后自动认领入账，留存迁移流水。
    """

    __tablename__ = "initial_points"
    __table_args__ = (
        UniqueConstraint("tenant_id", "phone", name="uq_initial_points_tenant_phone"),
        UniqueConstraint("tenant_id", "seq", name="uq_initial_points_tenant_seq"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    phone: Mapped[str] = mapped_column(String(20), comment="手机号（认领依据）")
    points: Mapped[int] = mapped_column(Integer, comment="期初积分")
    claimed_status: Mapped[str] = mapped_column(String(16), default="pending", comment="pending/claimed")
    claimed_member_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="认领会员ID")
    claim_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, comment="认领时间")
    remark: Mapped[str] = mapped_column(String(256), default="", comment="备注（来源系统等）")


class RechargeOrder(TenantBase):
    """储值订单（T3-03）：微信支付成功后本金+赠送入账。"""

    __tablename__ = "recharge_order"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True, comment="会员ID")
    package_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="套餐ID（自定义金额为空）")
    package_name: Mapped[str] = mapped_column(String(64), default="", comment="套餐名快照")
    price: Mapped[int] = mapped_column(Integer, comment="实付（分，入本金）")
    bonus: Mapped[int] = mapped_column(Integer, default=0, comment="赠送（分，入赠送）")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True, comment="pending/paid")
    transaction_id: Mapped[str] = mapped_column(String(64), default="", comment="微信交易号")
