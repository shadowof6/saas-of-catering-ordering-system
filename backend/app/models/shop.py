"""商品 / 分类模型（T2-01 / T2-02）。

金额一律使用整数「分」存储，避免浮点误差。
"""
from __future__ import annotations

from sqlalchemy import Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import Status
from app.db.base import TenantBase


class Category(TenantBase):
    """商品分类：支持排序、启用/禁用。"""

    __tablename__ = "category"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_category_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="商家内展示编号（从1起）")
    name: Mapped[str] = mapped_column(String(64), comment="分类名称")
    sort: Mapped[int] = mapped_column(Integer, default=0, comment="排序（小在前）")
    status: Mapped[str] = mapped_column(String(16), default=Status.ENABLED.value, comment="enabled/disabled")

    # ---- 阶段四：分类级消费赠券（单品配置优先于分类配置） ----
    gift_coupon_template_id: Mapped[int] = mapped_column(Integer, nullable=True, default=None, comment="分类赠券模板ID")
    gift_coupon_count: Mapped[int] = mapped_column(Integer, default=0, comment="分类赠券数量")


class Product(TenantBase):
    """商品：图片、价格、库存、上下架；预留阶段四赠券与阶段七新人福利字段。"""

    __tablename__ = "product"
    __table_args__ = (UniqueConstraint("tenant_id", "seq", name="uq_product_tenant_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="商家内展示编号（从1起）")
    category_id: Mapped[int] = mapped_column(Integer, index=True, comment="分类ID")
    name: Mapped[str] = mapped_column(String(128), comment="商品名称")
    image: Mapped[str] = mapped_column(String(512), default="", comment="图片URL")
    price: Mapped[int] = mapped_column(Integer, comment="售价（分）")
    stock: Mapped[int] = mapped_column(Integer, default=-1, comment="库存，-1 表示不限")
    is_on_sale: Mapped[bool] = mapped_column(Boolean, default=True, comment="上架状态")
    sort: Mapped[int] = mapped_column(Integer, default=0, comment="排序（小在前）")

    # ---- 阶段四：消费赠券（下单完成自动赠送活动券） ----
    gift_coupon_template_id: Mapped[int] = mapped_column(Integer, nullable=True, default=None, comment="赠券模板ID")
    gift_coupon_count: Mapped[int] = mapped_column(Integer, default=0, comment="赠券数量")

    # ---- 阶段七：新人福利商品 ----
    is_new_user_goods: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否新人福利商品")
    new_user_price: Mapped[int] = mapped_column(Integer, nullable=True, default=None, comment="新人优惠价（分）")
