"""阶段六/七补丁测试：新人福利全流程、退款作废赠券、榜单开关、积分过期口径。"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6399/9"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import app.models  # noqa: F401
from app.core.constants import Role
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.models.activity import CouponTemplate, CouponType
from app.models.member import Member
from app.models.new_user import MemberNewUserPurchase
from app.models.seat import Seat
from app.models.shop import Category, Product
from app.models.tenant import StoreConfig, Tenant
from app.models.user import MerchantUser


@pytest_asyncio.fixture
async def client():
    from app.main import app as fastapi_app

    async with SessionLocal() as db:
        conn = await db.connection()
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

        db.add(Tenant(id=1, name="测试店", is_enabled=True))
        db.add(StoreConfig(tenant_id=1, is_activity_enable=True, points_expire_days=90))
        db.add(MerchantUser(tenant_id=1, username="owner_a", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value))
        db.add(Category(tenant_id=1, seq=1, name="饮品"))
        # 新人福利商品：原价 15 元，新人价 9.9 元
        db.add(Product(tenant_id=1, seq=1, category_id=1, name="柠檬茶", price=1500,
                       is_new_user_goods=True, new_user_price=990))
        db.add(CouponType(tenant_id=1, type_name="A活动券"))
        db.add(CouponTemplate(tenant_id=1, name="买一送一", coupon_type_id=1, validity_type="after_days", after_days=7))
        db.add(Product(tenant_id=1, seq=2, category_id=1, name="珍珠奶茶", price=1500,
                       gift_coupon_template_id=1, gift_coupon_count=1))
        # 两个会员：新注册（有资格）/ 老会员（无资格）
        db.add(Member(tenant_id=1, nickname="新会员", register_time=datetime.now() - timedelta(days=1)))
        db.add(Member(tenant_id=1, nickname="老会员", register_time=datetime.now() - timedelta(days=30)))
        await db.commit()

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _member_token(client, member_id: int) -> dict:
    from app.core.security import create_token

    token = create_token(user_id=member_id, role=Role.CUSTOMER, tenant_id=1)
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}


async def _owner_headers(client) -> dict:
    r = await client.post("/api/v1/auth/login", json={"username": "owner_a", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.mark.asyncio
async def test_new_user_price_qualification(client):
    """T7-02/04：新人价仅对「注册7天内且未购买」会员下发；老会员只见原价。"""
    new_m = await _member_token(client, 1)
    old_m = await _member_token(client, 2)

    new_goods = (await client.get("/api/v1/shop/products", headers=new_m)).json()["data"]
    lemon = next(g for g in new_goods if g["name"] == "柠檬茶")
    assert lemon["new_user_price"] == 990

    old_goods = (await client.get("/api/v1/shop/products", headers=old_m)).json()["data"]
    lemon_old = next(g for g in old_goods if g["name"] == "柠檬茶")
    assert "new_user_price" not in lemon_old  # 老会员不下发新人价

    # 限购：新会员买一次后资格失效
    r = await client.post("/api/v1/shop/orders", headers=new_m,
                          json={"order_type": "takeaway", "items": [{"product_id": lemon["id"], "quantity": 1}]})
    order = r.json()["data"]
    assert order["items"][0]["price"] == 990  # 新人价成交
    await client.post(f"/api/v1/debug/orders/{order['id']}/mock-wechat-paid")
    OH = await _owner_headers(client)
    await client.post(f"/api/v1/orders/{order['id']}/complete", headers=OH)

    again = (await client.get("/api/v1/shop/products", headers=new_m)).json()["data"]
    lemon2 = next(g for g in again if g["name"] == "柠檬茶")
    assert "new_user_price" not in lemon2  # 已购买 -> 不再下发新人价（T7-05 退款也不返还）


@pytest.mark.asyncio
async def test_refund_voids_gift_coupons(client):
    """退款规则：已赠送活动券自动作废（T4-06/§4.1.5）。"""
    OH = await _owner_headers(client)
    m = await _member_token(client, 2)  # 老会员，原价买珍珠奶茶（赠券商品）

    r = await client.post("/api/v1/shop/orders", headers=m,
                          json={"order_type": "takeaway", "items": [{"product_id": 2, "quantity": 1}]})
    order_id = r.json()["data"]["id"]
    await client.post(f"/api/v1/debug/orders/{order_id}/mock-wechat-paid")
    done = (await client.post(f"/api/v1/orders/{order_id}/complete", headers=OH)).json()
    gift_no = done["data"]["gift_coupons"][0]

    # 退款 -> 赠券作废
    await client.post(f"/api/v1/orders/{order_id}/refund", headers=OH)
    from sqlalchemy import select
    from app.core.tenant_context import set_tenant_context
    from app.models.activity import Coupon
    async with SessionLocal() as db:
        set_tenant_context(None)
        coupon = (await db.execute(select(Coupon).where(Coupon.coupon_no == gift_no))).scalar_one()
        assert coupon.status == "voided"
        set_tenant_context(None)


@pytest.mark.asyncio
async def test_leaderboard_switch_and_ranking(client):
    """T6-04/05：榜单按开关返回；排名按周期内流水净增。"""
    OH = await _owner_headers(client)
    m1 = await _member_token(client, 1)

    # 关闭周榜 -> enabled=False
    pr = await client.put("/api/v1/store/config", headers=OH,
                       json={"leaderboard_weekly": False, "points_expire_days": 90})
    print("PATCH resp:", pr.status_code, pr.text[:200])
    r = (await client.get("/api/v1/shop/leaderboard", params={"period": "week"}, headers=m1)).json()["data"]
    print("LB after disable:", r)
    assert r["enabled"] is False

    # 重新开启 -> 会员有流水（积分调整 100）后进榜
    await client.put("/api/v1/store/config", headers=OH, json={"leaderboard_weekly": True})
    await client.post("/api/v1/members/1/points-adjust", headers=OH,
                      json={"delta": 100, "remark": "活动奖励"})
    r = (await client.get("/api/v1/shop/leaderboard", params={"period": "week"}, headers=m1)).json()["data"]
    assert r["enabled"] is True and r["items"][0]["nickname"] == "新会员" and r["items"][0]["gained"] == 100
