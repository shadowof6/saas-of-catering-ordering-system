"""商品/分类/坐席/订单 Schema（阶段二）。"""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, model_validator


# ---------- 分类 ----------

class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    sort: int = 0
    gift_coupon_template_id: Optional[int] = None
    gift_coupon_count: int = 0


class CategoryUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    sort: Optional[int] = None
    status: Optional[str] = Field(default=None, pattern="^(enabled|disabled)$")
    gift_coupon_template_id: Optional[int] = None
    gift_coupon_count: Optional[int] = None


# ---------- 商品 ----------

class ProductCreateRequest(BaseModel):
    category_id: int
    name: str = Field(min_length=1, max_length=128)
    image: str = Field(default="", max_length=512)
    price: int = Field(ge=0, description="售价（分）")
    stock: int = Field(default=-1, description="库存，-1 不限")
    sort: int = 0
    is_on_sale: bool = True
    gift_coupon_template_id: Optional[int] = None
    gift_coupon_count: int = 0
    is_new_user_goods: bool = False
    new_user_price: Optional[int] = Field(default=None, ge=0)


class ProductUpdateRequest(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = Field(default=None, max_length=128)
    image: Optional[str] = Field(default=None, max_length=512)
    price: Optional[int] = Field(default=None, ge=0)
    stock: Optional[int] = None
    sort: Optional[int] = None
    is_on_sale: Optional[bool] = None
    gift_coupon_template_id: Optional[int] = None
    gift_coupon_count: Optional[int] = None
    is_new_user_goods: Optional[bool] = None
    new_user_price: Optional[int] = Field(default=None, ge=0)


class ProductOut(BaseModel):
    id: int
    seq: int = 0
    category_id: int
    name: str
    image: str
    price: int
    stock: int
    sort: int
    is_on_sale: bool
    gift_coupon_template_id: Optional[int] = None
    gift_coupon_count: int = 0
    is_new_user_goods: bool = False
    new_user_price: Optional[int] = None

    class Config:
        from_attributes = True


# ---------- 活动分组（T4-01） ----------

class GroupCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    sort: int = 0


class GroupUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    sort: Optional[int] = None
    status: Optional[str] = Field(default=None, pattern="^(enabled|disabled)$")


class GroupOut(BaseModel):
    id: int
    name: str
    sort: int
    status: str
    seat_count: int = 0


class BatchMoveSeatsRequest(BaseModel):
    """活动区坐席批量迁移分组（T4-01）。"""

    seat_ids: List[int] = Field(min_length=1)
    target_group_id: int


# ---------- 坐席 ----------

class SeatCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    # 活动区坐席必须归属分组；不传 = 堂食坐席（无分组）
    group_id: Optional[int] = None


class SeatUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    is_enabled: Optional[bool] = None
    # 单个坐席迁移分组（堂食坐席不可迁移）
    group_id: Optional[int] = None


class SeatOut(BaseModel):
    id: int
    name: str
    token: str
    is_enabled: bool

    class Config:
        from_attributes = True


# ---------- 订单 ----------

class CartLineRequest(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=99)


class OrderSubmitRequest(BaseModel):
    """顾客提交订单（T2-05）：order_type 必选，未选 422。"""

    order_type: str = Field(pattern="^(dine_in|takeaway)$", description="堂食/打包（必选）")
    items: List[CartLineRequest] = Field(min_length=1)
    seat_token: Optional[str] = None
    remark: str = Field(default="", max_length=256)

    @model_validator(mode="after")
    def check_items(self):
        # 堂食可关联坐席（非强制）；打包不带坐席
        if self.order_type == "takeaway" and self.seat_token:
            raise ValueError("打包订单无需坐席码")
        return self


class OrderItemOut(BaseModel):
    id: int
    product_id: int
    name: str
    price: int
    quantity: int
    amount: int

    class Config:
        from_attributes = True


class OrderOut(BaseModel):
    id: int
    order_no: str
    order_type: str
    status: str
    total_amount: int
    balance_paid: int
    wechat_paid: int
    pay_type: str
    seat_id: Optional[int] = None
    remark: str
    items: List[OrderItemOut] = []

    class Config:
        from_attributes = True
