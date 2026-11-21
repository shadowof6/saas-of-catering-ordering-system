"""一键重置演示数据（开发环境专用）。

用法：
    1. 停止后端（关掉启动窗口）
    2. cd /d D:\\saas\\backend
    3. set DATABASE_URL=sqlite+aiosqlite:///./dev.db
    4. D:\\anaconda\\python.exe scripts\\reset_demo.py
    5. 重新启动后端
    6. 小程序端：开发者工具 → 清除缓存 → 清除全部缓存 → 编译（清除旧 token）

重置后数据：
- 平台管理员 admin / admin123456
- 商家「测试奶茶店」店长 owner1 / owner12345（活动开关=开）
- 券类型 A/B、模板「买一送一券」、分组「主舞台组」、活动区坐席（配赠券/新人价商品）
- 储值套餐 充100送20、活动发布、期初积分
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.constants import Role, Status  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.activity import (  # noqa: E402
    CouponTemplate,
    CouponType,
    StoreActivity,
)
from app.models.activity_group import ActivityGroup  # noqa: E402
from app.models.member import Member  # noqa: E402
from app.models.member_ext import (  # noqa: E402
    InitialPoints,
    RechargePackage,
)
from app.models.seat import Seat  # noqa: E402
from app.models.shop import Category, Product  # noqa: E402
from app.models.tenant import StoreConfig, Tenant  # noqa: E402
from app.models.user import MerchantUser, PlatformAdmin  # noqa: E402


async def main() -> None:
    # 1) 重建全部表（清空旧数据）
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    print("[1/4] 数据表已重建")

    async with SessionLocal() as db:
        # 2) 平台 + 商家 + 店长
        db.add(PlatformAdmin(username=settings.PLATFORM_ADMIN_USERNAME,
                             password_hash=hash_password(settings.PLATFORM_ADMIN_PASSWORD),
                             real_name="平台管理员"))
        db.add(Tenant(id=1, name="测试奶茶店", contact_phone="13800000000",
                      package_name="年费版", is_enabled=True))
        db.add(StoreConfig(tenant_id=1, is_activity_enable=True))
        db.add(MerchantUser(tenant_id=1, username="owner1",
                            password_hash=hash_password("owner12345"),
                            real_name="店长", role=Role.MERCHANT_OWNER.value))
        db.add(MerchantUser(tenant_id=1, username="service1",
                            password_hash=hash_password("service123"),
                            real_name="服务员小王", role=Role.MERCHANT_STAFF.value))
        print("[2/4] 商家与账号已创建（owner1/owner12345，service1/service123）")

        # 3) 商品体系（含赠券、新人价配置）
        db.add_all([
            Category(tenant_id=1, seq=1, name="饮品"),
            Category(tenant_id=1, seq=2, name="小吃"),
        ])
        db.add_all([
            Product(tenant_id=1, seq=1, category_id=1, name="珍珠奶茶", price=1500, stock=100,
                    gift_coupon_template_id=1, gift_coupon_count=1),
            Product(tenant_id=1, seq=2, category_id=1, name="柠檬茶", price=800, stock=50,
                    is_new_user_goods=True, new_user_price=490),
            Product(tenant_id=1, seq=3, category_id=1, name="牛油果奶昔", price=1200, stock=-1),
            Product(tenant_id=1, seq=4, category_id=2, name="薯条", price=800, stock=30),
        ])
        print("[3/4] 商品已创建（珍珠奶茶赠券 / 柠檬茶新人价4.9）")

        # 4) 活动 + 储值 + 期初积分 + 门店活动
        db.add(CouponType(tenant_id=1, type_name="A活动券"))
        db.add(CouponType(tenant_id=1, type_name="B活动券"))
        db.add(CouponTemplate(tenant_id=1, name="买一送一券", coupon_type_id=1,
                              validity_type="after_days", after_days=7))
        db.add(ActivityGroup(tenant_id=1, seq=1, name="主舞台组"))
        db.add(Seat(tenant_id=1, kind="activity", seq=1, name="活动1号", group_id=1))
        db.add(Seat(tenant_id=1, kind="dining", seq=1, name="A01"))
        db.add(RechargePackage(tenant_id=1, name="充100送20", price=10000, bonus=2000))
        db.add(InitialPoints(tenant_id=1, phone="13811112222", points=300, remark="旧系统迁移"))
        db.add(StoreActivity(tenant_id=1, name="周年庆活动", rule_desc="现场签到参与活动，福利多多"))
        await db.commit()
        print("[4/4] 活动/储值/期初积分已配置")
    print("\n[OK] 演示数据重置完成，请重新启动后端并清除小程序缓存")


if __name__ == "__main__":
    asyncio.run(main())
