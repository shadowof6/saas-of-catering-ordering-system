"""v1 路由聚合。"""
from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    activity_groups,
    agreements,
    auth,
    uploads,
    categories,
    coupons,
    debug,
    health,
    logs,
    member_shop,
    members,
    orders,
    products,
    seats,
    shop,
    store,
    tenants,
    verify,
)
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(agreements.router, prefix="/agreements", tags=["agreements"])
api_router.include_router(uploads.router, prefix="/uploads", tags=["uploads"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(tenants.router, prefix="/platform/tenants", tags=["platform"])
api_router.include_router(store.router, prefix="/store", tags=["store"])
api_router.include_router(logs.router, prefix="/logs", tags=["logs"])
api_router.include_router(accounts.router, prefix="/accounts", tags=["accounts"])

# 阶段二：商品与点餐
api_router.include_router(categories.router, prefix="/categories", tags=["categories"])
api_router.include_router(activity_groups.router, prefix="/activity-groups", tags=["activity-groups"])
api_router.include_router(products.router, prefix="/products", tags=["products"])
api_router.include_router(seats.router, prefix="/seats", tags=["seats"])
api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
api_router.include_router(shop.router, prefix="/shop", tags=["shop"])  # 顾客端（游客可访问）
api_router.include_router(member_shop.router, prefix="/shop", tags=["member"])  # 顾客会员（T3-01/03/04）
api_router.include_router(members.router, tags=["members"])  # 商家后台会员管理（T3-02/04）
api_router.include_router(coupons.router, tags=["coupons"])  # 券类型/模板/活动券/活动发布（T4-03~08）
api_router.include_router(verify.router, prefix="/verify", tags=["verify"])  # 核销小程序（T4-06）

# 开发调试（生产不注册）
if settings.DEBUG:
    api_router.include_router(debug.router, prefix="/debug", tags=["debug"])
