"""活动体系模型（阶段四：T4-02 签到 / T4-03 券类型 / T4-04 券模板 / T4-05 赠券 / T4-06 活动券 / T4-08 活动发布）。

红线（需求 §11）：
- 核销后不自动发积分，必须人工发放（记录发放状态）；
- 过期券彻底失效禁止核销，仅支持手动重新赠券补发；
- 券类型三层校验中的第三层依据：券的 coupon_type_id 必须等于核销端当前选定类型。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import Status
from app.db.base import TenantBase


class CouponType(TenantBase):
    """活动券类型（T4-03）：如 A 活动券 / 周年活动券。被券模板引用时禁删。"""

    __tablename__ = "coupon_type"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_coupon_type_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    type_name: Mapped[str] = mapped_column(String(64), comment="券类型名称")
    remark: Mapped[str] = mapped_column(String(256), default="", comment="备注")
    status: Mapped[str] = mapped_column(String(16), default=Status.ENABLED.value, comment="enabled/disabled")


class CouponTemplate(TenantBase):
    """活动券模板（T4-04）：一模板只归属一个券类型（coupon_type_id 非空）。"""

    __tablename__ = "coupon_template"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_coupon_template_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="券名称")
    coupon_type_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属券类型（必选，生成的券继承）")
    validity_type: Mapped[str] = mapped_column(String(16), comment="fixed 固定时间 / after_days 领取后N天")
    fixed_start: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, comment="固定-生效时间")
    fixed_end: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, comment="固定-失效时间")
    after_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="领取后 N 天有效")
    use_rule: Mapped[str] = mapped_column(String(256), default="", comment="使用规则")
    stack_rule: Mapped[str] = mapped_column(String(256), default="", comment="叠加规则")
    status: Mapped[str] = mapped_column(String(16), default=Status.ENABLED.value, comment="enabled/disabled")


class Coupon(TenantBase):
    """活动券（T4-05/06）：消费赠券/手动补发生成；核销三层校验对象。"""

    __tablename__ = "coupon"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    coupon_no: Mapped[str] = mapped_column(String(64), unique=True, comment="券号（动态防伪造）")
    template_id: Mapped[int] = mapped_column(Integer, comment="券模板ID")
    coupon_type_id: Mapped[int] = mapped_column(Integer, index=True, comment="券类型（继承自模板）")
    member_id: Mapped[int] = mapped_column(Integer, index=True, comment="归属会员")
    source: Mapped[str] = mapped_column(String(16), default="gift", comment="gift 消费赠券 / manual 手动补发")
    source_order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="来源订单ID")

    status: Mapped[str] = mapped_column(String(16), default="unused", index=True,
                                        comment="unused/used/voided/expired")
    receive_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, comment="领取时间")
    expire_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, comment="有效期至")

    used_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    verify_operator_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="核销人（服务员账号）")
    verify_coupon_type_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="核销时选定的目标券类型（审计依据）")
    verify_group_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="核销依据的签到分组")

    points_granted: Mapped[bool] = mapped_column(Boolean, default=False, comment="积分是否已人工发放")
    points_amount: Mapped[int] = mapped_column(Integer, default=0, comment="人工发放的积分数量")
    points_remark: Mapped[str] = mapped_column(String(256), default="", comment="发放备注")


class CheckInRecord(TenantBase):
    """活动区签到（T4-02）：同一会员重复签到覆盖旧记录。"""

    __tablename__ = "check_in_record"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True, comment="会员ID")
    seat_id: Mapped[int] = mapped_column(Integer, comment="活动区坐席ID")
    group_id: Mapped[int] = mapped_column(Integer, index=True, comment="所属活动分组")
    check_in_time: Mapped[datetime] = mapped_column(DateTime, comment="签到时间（有效期 1 小时，重复签到覆盖刷新）")


class StoreActivity(TenantBase):
    """门店活动发布（T4-08）：仅前端展示用，不绑定任何线上奖励。"""

    __tablename__ = "store_activity"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_store_activity_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(128), comment="活动名称")
    start_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    end_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    rule_desc: Mapped[str] = mapped_column(Text, default="", comment="活动规则说明（纯展示）")
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否发布")
