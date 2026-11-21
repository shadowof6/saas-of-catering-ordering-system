"""多租户隔离专项测试（T8-05，需求 §5.1 / §10）。

覆盖维度：
1. ORM 层：跨租户读被拦截（租户上下文隔离）
2. 顾客端 API：跨租户商品 / 订单不可见
3. 店长后台：跨租户分类 / 会员不可见
4. 核销端：跨租户券核销被三层校验拦截
5. 登录歧义：同用户名跨商家按租户精确匹配
"""
from __future__ import annotations

import os
from datetime import datetime

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import app.models  # noqa: F401
from app.core.constants import Role
from app.core.security import hash_password
from app.core.tenant_context import set_tenant_context
from app.db.base import Base
from app.db.session import SessionLocal
from app.models.activity import Coupon, CouponTemplate, CouponType
from app.models.activity_group import ActivityGroup
from app.models.member import Member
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
        # 商家 A（完整演示数据）
        db.add(Tenant(id=1, name="商家A", is_enabled=True))
        db.add(StoreConfig(tenant_id=1, is_activity_enable=True))
        db.add(MerchantUser(tenant_id=1, username="ownerA",
                            password_hash=hash_password("pwa12345"), role=Role.MERCHANT_OWNER.value))
        db.add(Category(tenant_id=1, seq=1, name="A-饮品"))
        db.add(Product(tenant_id=1, seq=1, category_id=1, name="A-珍珠奶茶", price=1500))
        db.add(Seat(tenant_id=1, kind="activity", seq=1, name="A-活动1号", group_id=1))
        db.add(ActivityGroup(tenant_id=1, seq=1, name="A-主舞台组"))
        db.add(Member(tenant_id=1, nickname="A-会员", phone="13800000001", points=100))
        db.add(CouponType(tenant_id=1, type_name="A券"))
        db.add(CouponTemplate(tenant_id=1, name="A-模板", coupon_type_id=1,
                              validity_type="after_days", after_days=7))
        db.add(Coupon(tenant_id=1, coupon_no="COUPONA000001", template_id=1, coupon_type_id=1,
                      member_id=1, receive_time=datetime.now()))
        # 商家 B
        db.add(Tenant(id=2, name="商家B", is_enabled=True))
        db.add(MerchantUser(tenant_id=2, username="ownerA",
                            password_hash=hash_password("pwb12345"), role=Role.MERCHANT_OWNER.value))
        db.add(Category(tenant_id=2, seq=1, name="B-品类"))
        db.add(Product(tenant_id=2, seq=1, category_id=2, name="B-商品", price=2000))
        db.add(Member(tenant_id=2, nickname="B-会员", phone="13800000002"))
        await db.commit()

    # 清理限流计数（测试中的失败登录会累积锁定）
    import redis as redis_lib

    rc = redis_lib.from_url("redis://localhost:6379/0")
    try:
        for key in rc.scan_iter("login:fail:*"):
            rc.delete(key)
    except Exception:
        pass  # Redis 不可用时登录限流自动降级

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _owner_headers(client, tenant_id: int) -> dict:
    passwords = {1: "pwa12345", 2: "pwb12345"}
    r = await client.post("/api/v1/auth/login",
                          json={"username": "ownerA", "password": passwords[tenant_id],
                                "tenant_id": tenant_id})
    assert r.status_code == 200, f"店长{tenant_id} 登录失败: {r.text}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def _customer_token(client, member_id: int) -> str:
    from app.core.security import create_token

    async with SessionLocal() as db:
        set_tenant_context(None)
        m = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one()
        m.openid = f"debug-open-{member_id}"
        await db.commit()
        set_tenant_context(None)
    r = await client.post("/api/v1/shop/auth/login",
                          json={"debug_openid": f"open-{member_id}", "privacy_agreed": True},
                          headers={"X-Tenant-Id": "1"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["token"]


@pytest.mark.asyncio
async def test_orm_cross_tenant_read_isolated(client):
    """① ORM 层：租户上下文下，跨租户行不可读。"""
    from sqlalchemy import select

    from app.core.tenant_context import set_tenant_context as set_ctx

    async with SessionLocal() as db:
        db.add(Product(tenant_id=1, seq=101, category_id=1, name="A商品", price=1500))
        db.add(Product(tenant_id=2, seq=101, category_id=1, name="B商品", price=2000))
        await db.commit()  # 高位序号避开 fixture 既有数据

        set_ctx(None)
        rows = (await db.execute(select(Product))).scalars().all()
        assert len(rows) == 2

        set_ctx_of(1)
        rows = (await db.execute(select(Product))).scalars().all()
        assert len(rows) == 1 and rows[0].tenant_id == 1, "租户1 看到了租户2 的商品！"

        set_ctx_of(2)
        rows = (await db.execute(select(Product))).scalars().all()
        assert len(rows) == 1 and rows[0].tenant_id == 2, "租户2 看到了租户1 的商品！"
        set_ctx(None)


def set_ctx_of(tenant_id):
    from app.core.tenant_context import TenantContext, set_tenant_context

    from app.core.constants import Role

    set_tenant_context(TenantContext(user_id=0, role=Role.MERCHANT_OWNER, tenant_id=tenant_id))


@pytest.mark.asyncio
async def test_customer_api_isolation(client):
    """② 顾客端 API：X-Tenant-Id 决定数据边界，跨租户不可见。"""
    token1 = await _customer_token(client, 1)
    H1 = {"Authorization": f"Bearer {token1}", "X-Tenant-Id": "1"}
    token2 = await _customer_token(client, 2)
    H2 = {"Authorization": f"Bearer {token2}", "X-Tenant-Id": "2"}

    g1 = (await client.get("/api/v1/shop/products", headers=H1)).json()["data"]
    g2 = (await client.get("/api/v1/shop/products", headers=H2)).json()["data"]
    assert [g["name"] for g in g1] == ["A-珍珠奶茶"]
    assert [g["name"] for g in g2] == ["B-商品"]

    # 店1 顾客下单，店2 顾客查不到该订单
    r = await client.post("/api/v1/shop/orders", headers=H1,
                          json={"order_type": "takeaway", "items": [{"product_id": 1, "quantity": 1}]})
    assert r.status_code == 201
    my_orders1 = (await client.get("/api/v1/shop/orders", headers=H1)).json()["data"]
    assert len(my_orders1) == 1
    my_orders2 = (await client.get("/api/v1/shop/orders", headers=H2)).json()["data"]
    assert len(my_orders2) == 0


@pytest.mark.asyncio
async def test_admin_cross_tenant_visibility(client):
    """③ 店长后台：各商家只看到自己的分类 / 会员，跨租户改写无效。"""
    HA = await _owner_headers(client, 1)
    cats_a = (await client.get("/api/v1/categories", headers=HA)).json()["data"]
    assert [c["name"] for c in cats_a] == ["A-饮品"]
    # 跨租户改写：商家A 店长改商家B 的分类 → 404（按租户过滤，不存在）
    r = await client.patch("/api/v1/categories/2", headers=HA, json={"name": "篡改"})
    assert r.status_code == 404
    # 商家B 视角
    HB = await _owner_headers(client, 2)
    cats_b = (await client.get("/api/v1/categories", headers=HB)).json()["data"]
    assert [c["name"] for c in cats_b] == ["B-品类"]


@pytest.mark.asyncio
async def test_verify_cross_tenant_redeem_blocked(client):
    """④ 核销端：跨租户券号核销被三层校验拦截（券号无效）。"""
    HA = await _owner_headers(client, 1)
    # 商家A 的券 + 会籍
    r = await client.post("/api/v1/verify/reissue",
                          json={"member_id": 1, "template_id": 1}, headers=HA)
    assert r.status_code == 200, r.text
    coupon_no = r.json()["data"]["coupon_no"]

    # 商家B 店长（跨租户）选类型后核销商家A 的券 → 券不在其租户 → 拦截
    HB = await _owner_headers(client, 2)
    await client.post("/verify/session", json={"coupon_type_id": 1}, headers=HB)
    r = await client.post("/verify/redeem", json={"coupon_no": coupon_no}, headers=HB)
    assert r.status_code == 400 and r.json()["code"] == "COUPON_INVALID", r.text


@pytest.mark.asyncio
async def test_login_same_username_different_tenants(client):
    """⑤ 登录歧义：同用户名跨商家，tenant_id 精确匹配。"""
    r1 = await client.post("/api/v1/auth/login",
                           json={"username": "ownerA", "password": "pwa12345", "tenant_id": 1})
    print("DEBUG r1:", r1.status_code, r1.text[:200])
    assert r1.status_code == 200 and r1.json()["tenant_id"] == 1
    r2 = await client.post("/api/v1/auth/login",
                           json={"username": "ownerA", "password": "pwb12345", "tenant_id": 2})
    assert r2.status_code == 200 and r2.json()["tenant_id"] == 2
