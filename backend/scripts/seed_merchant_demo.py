"""为指定商家灌入演示数据（增量操作，不影响其他商家）。

用法：
    cd /d D:\\saas\\backend
    D:\\anaconda\\python.exe scripts\\seed_merchant_demo.py [tenant_id]

行为：
- 商家不存在 → 自动创建（店长 owner{N}/owner12345）
- 清空该商家的旧业务数据后灌入演示数据（分类/商品/券/坐席/分组/套餐/期初积分/活动）
- 其他商家的数据完全不动
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select  # noqa: E402

from app.core.constants import Role  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.activity import Coupon, CouponTemplate, CouponType, StoreActivity  # noqa: E402
from app.models.activity_group import ActivityGroup  # noqa: E402
from app.models.member import Member  # noqa: E402
from app.models.member_ext import InitialPoints, RechargePackage  # noqa: E402
from app.models.seat import Seat  # noqa: E402
from app.models.shop import Category, Product  # noqa: E402
from app.models.tenant import StoreConfig, Tenant  # noqa: E402
from app.models.user import MerchantUser  # noqa: E402


async def main(tenant_id: int) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)  # 幂等建表

    async with SessionLocal() as db:
        # 1) 商家不存在则创建
        tenant = (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(id=tenant_id, name=f"商家{tenant_id}", is_enabled=True)
            db.add(tenant)
            await db.flush()
            print(f"[create] 商家 #{tenant_id}: {tenant.name}")

        # 2) 店长不存在则创建
        owner = (
            await db.execute(
                select(MerchantUser).where(
                    MerchantUser.tenant_id == tenant_id, MerchantUser.role == Role.MERCHANT_OWNER.value
                )
            )
        ).scalars().first()
        if owner is None:
            db.add(MerchantUser(
                tenant_id=tenant_id, username=f"owner{tenant_id}",
                password_hash=hash_password("owner12345"),
                real_name="店长", role=Role.MERCHANT_OWNER.value,
            ))
            await db.commit()
            print(f"[create] 店长 owner{tenant_id} / owner12345")

        # 3) 清空该商家旧业务数据（仅本商家，其他商家不受影响）
        for table in (Coupon, CouponTemplate, CouponType, StoreActivity,
                      Category, Product, Seat, ActivityGroup,
                      RechargePackage, InitialPoints):
            await db.execute(delete(table).where(table.tenant_id == tenant_id))
        await db.commit()
        print(f"[clean] 商家 #{tenant_id} 旧业务数据已清空（其他商家不受影响）")

        # 4) 灌入演示数据（编号从 1 起）
        # 门店配置已存在则沿用并确保活动开关开启，不存在才新建
        config = (
            await db.execute(select(StoreConfig).where(StoreConfig.tenant_id == tenant_id))
        ).scalar_one_or_none()
        if config is None:
            db.add(StoreConfig(tenant_id=tenant_id, is_activity_enable=True))
        else:
            config.is_activity_enable = True
        db.add_all([
            Category(tenant_id=tenant_id, seq=1, name="饮品"),
            Category(tenant_id=tenant_id, seq=2, name="小吃"),
        ])
        db.add(CouponType(tenant_id=tenant_id, type_name="A活动券"))
        db.add(CouponType(tenant_id=tenant_id, type_name="B活动券"))
        db.add(CouponTemplate(tenant_id=tenant_id, name="买一送一券", coupon_type_id=1,
                              validity_type="after_days", after_days=7))
        db.add(Product(tenant_id=tenant_id, seq=1, category_id=1, name="招牌饮品", price=1500, stock=100,
                       gift_coupon_template_id=1, gift_coupon_count=1))
        db.add(Product(tenant_id=tenant_id, seq=2, category_id=1, name="新品特调", price=800, stock=50,
                       is_new_user_goods=True, new_user_price=490))
        db.add(ActivityGroup(tenant_id=tenant_id, name="主舞台组"))
        db.add(Seat(tenant_id=tenant_id, kind="activity", seq=1, name="活动1号", group_id=1))
        db.add(Seat(tenant_id=tenant_id, kind="dining", seq=1, name="A01"))
        db.add(RechargePackage(tenant_id=tenant_id, name="充100送20", price=10000, bonus=2000))
        db.add(InitialPoints(tenant_id=tenant_id, phone="13811112222", points=300, remark="旧系统迁移"))
        db.add(StoreActivity(tenant_id=tenant_id, name="周年庆活动", rule_desc="现场签到参与活动"))
        await db.commit()
        print("[seed] 演示数据已灌入（招牌饮品赠A券 / 新品特调新人价4.9 / 活动+堂食坐席）")
    print(f"\n[OK] 商家 #{tenant_id} 就绪。小程序 config.js 的 TENANT_ID 改为 {tenant_id} 重新编译即可体验")


if __name__ == "__main__":
    tid = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    asyncio.run(main(tid))
