"""阶段二点餐链路冒烟测试（sqlite 内存库）。

覆盖：T2-01/02 分类商品、T2-03 坐席、T2-05/06 订单（堂食/打包必选校验）、
T2-07 余额优先支付（赠送先扣）、T2-08 打印任务（打包标识）、T2-09 完成/退款。
"""
from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6399/9"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import app.models  # noqa: F401
from app.core.constants import Role
from app.core.security import hash_password
from app.core.tenant_context import TenantContext, set_tenant_context
from app.db.base import Base
from app.db.session import SessionLocal
from app.models.member import Member
from app.models.order import Order
from app.models.seat import Seat
from app.models.shop import Category, Product
from app.models.tenant import Tenant
from app.models.user import MerchantUser


@pytest_asyncio.fixture
async def client():
    from app.main import app as fastapi_app

    async with SessionLocal() as db:
        conn = await db.connection()
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

        db.add(Tenant(id=1, name="测试奶茶店", is_enabled=True))
        db.add_all([Category(tenant_id=1, seq=1, name="饮品"), Category(tenant_id=1, seq=2, name="小吃")])
        db.add_all([
            Product(tenant_id=1, seq=1, category_id=1, name="奶茶", price=1500, stock=100),
            Product(tenant_id=1, seq=2, category_id=1, name="咖啡", price=2000, stock=-1),
            Product(tenant_id=1, seq=3, category_id=2, name="薯条", price=800, stock=10),
        ])
        db.add(Seat(tenant_id=1, kind="dining", seq=1, name="A01"))
        db.add(Member(tenant_id=1, nickname="测试会员", balance_principal=1000, balance_bonus=800))
        db.add(MerchantUser(tenant_id=1, username="owner_a", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value))
        await db.commit()

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _member_token(client, member_id: int) -> str:
    """为指定会员签发顾客 token（测试辅助）。"""
    from app.core.security import create_token

    return create_token(user_id=member_id, role=Role.CUSTOMER, tenant_id=1)


async def _owner_headers(client) -> dict:
    r = await client.post("/api/v1/auth/login", json={"username": "owner_a", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.mark.asyncio
async def test_category_product_crud(client):
    """T2-01/02：分类与商品管理。"""
    h = await _owner_headers(client)
    r = await client.get("/api/v1/categories", headers=h)
    assert [c["name"] for c in r.json()["data"]] == ["饮品", "小吃"]

    # 有商品的分类禁止删除
    r = await client.delete("/api/v1/categories/1", headers=h)
    assert r.status_code == 400 and r.json()["code"] == "CATEGORY_IN_USE"

    r = await client.get("/api/v1/products", headers=h)
    assert len(r.json()["data"]) == 3

    # 改价留痕
    r = await client.patch("/api/v1/products/1", json={"price": 1600}, headers=h)
    assert r.json()["data"]["price"] == 1600


@pytest.mark.asyncio
async def test_activity_group_and_seat_management(client):
    """T4-01：活动分组管理 + 活动区坐席（必须归属分组/批量迁移/有坐席禁删）。"""
    h = await _owner_headers(client)

    # 创建分组
    r = await client.post("/api/v1/activity-groups", json={"name": "主舞台组"}, headers=h)
    assert r.status_code == 200 and r.json()["code"] == 0, r.text
    group_id = r.json()["data"]["id"]

    # 活动区坐席必须归属分组：不传 group_id 创建的是堂食坐席
    r = await client.post("/api/v1/seats", json={"name": "A01"}, headers=h)
    assert r.json()["data"]["is_activity"] is False

    # 活动区坐席（带分组）
    r = await client.post("/api/v1/seats", json={"name": "活动1号", "group_id": group_id}, headers=h)
    assert r.status_code == 200 and r.json()["data"]["is_activity"] is True, r.text
    activity_seat_id = r.json()["data"]["id"]

    # 分组列表带坐席数
    groups = (await client.get("/api/v1/activity-groups", headers=h)).json()["data"]
    assert groups[0]["seat_count"] == 1

    # 分组下有坐席 -> 禁止删除
    r = await client.delete(f"/api/v1/activity-groups/{group_id}", headers=h)
    assert r.status_code == 400 and r.json()["code"] == "GROUP_HAS_SEATS"

    # 建第二个分组并批量迁移
    r = await client.post("/api/v1/activity-groups", json={"name": "卡座区组"}, headers=h)
    group2 = r.json()["data"]["id"]
    r = await client.post("/api/v1/seats/batch-move",
                          json={"seat_ids": [activity_seat_id], "target_group_id": group2}, headers=h)
    assert len(r.json()["data"]["moved"]) == 1, r.text

    # 堂食坐席不可迁移（跳过）
    dining_id = (await client.get("/api/v1/seats", params={"type": "dining"}, headers=h)).json()["data"][0]["id"]
    r = await client.post("/api/v1/seats/batch-move",
                          json={"seat_ids": [dining_id], "target_group_id": group2}, headers=h)
    assert r.json()["data"]["skipped"] == [dining_id]

    # 坐席类型筛选
    acts = (await client.get("/api/v1/seats", params={"type": "activity", "group_id": group2}, headers=h)).json()["data"]
    assert len(acts) == 1 and acts[0]["id"] == activity_seat_id

    # 迁移空组后可删除
    r = await client.delete(f"/api/v1/activity-groups/{group_id}", headers=h)
    assert r.json()["code"] == 0


@pytest.mark.asyncio
async def test_order_type_required(client):
    """T2-05：堂食/打包必选；游客可下单（需求 §2/§4.2.2/§8）。"""
    # 游客下单（无 token）→ 正常创建，原价成交
    r = await client.post("/api/v1/shop/orders", headers={"X-Tenant-Id": "1"},
                          json={"order_type": "takeaway", "items": [{"product_id": 1, "quantity": 1}]})
    assert r.status_code == 201 and r.json()["data"]["total_amount"] == 1500, r.text

    token = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}

    # 缺 order_type -> 422
    r = await client.post("/api/v1/shop/orders", json={"items": [{"product_id": 1, "quantity": 1}]}, headers=MH)
    assert r.status_code == 422

    # 堂食不带坐席码（可选关联）-> 201 正常创建
    r = await client.post("/api/v1/shop/orders",
                          json={"order_type": "dine_in", "items": [{"product_id": 1, "quantity": 1}]}, headers=MH)
    assert r.status_code == 201 and r.json()["data"]["seat_id"] is None, r.text

    # 打包带坐席 -> 422
    r = await client.post("/api/v1/shop/orders",
                          json={"order_type": "takeaway", "seat_token": "abc",
                                "items": [{"product_id": 1, "quantity": 1}]}, headers=MH)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_guest_dine_in_flow(client):
    """游客堂食下单 -> 模拟微信支付 -> 完成 -> 打印（含桌位）。"""
    from sqlalchemy import select
    async with SessionLocal() as db:
        set_tenant_context(None)
        token = (await db.execute(select(Seat).where(Seat.name == "A01"))).scalar_one().token
    set_tenant_context(None)

    r = await client.get("/api/v1/shop/seat", params={"c": token}, headers={"X-Tenant-Id": "1"})
    assert r.json()["data"]["name"] == "A01"

    # 会员堂食下单
    mt = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {mt}", "X-Tenant-Id": "1"}
    r = await client.post("/api/v1/shop/orders", headers=MH,
                          json={"order_type": "dine_in", "seat_token": token,
                                "items": [{"product_id": 1, "quantity": 2}, {"product_id": 3, "quantity": 1}]})
    assert r.status_code == 201, r.text
    order = r.json()["data"]
    assert order["total_amount"] == 1500 * 2 + 800  # 3800 分

    # 库存扣减
    h = await _owner_headers(client)
    products = (await client.get("/api/v1/products", headers=h)).json()["data"]
    assert {p["id"]: p["stock"] for p in products}[1] == 98

    # 支付（游客无余额 -> 全额微信；DEBUG 通道未配置 -> 待支付）
    r = await client.post(f"/api/v1/shop/orders/{order['id']}/pay", headers={"X-Tenant-Id": "1"})
    assert r.json()["data"]["status"] == "pending_pay"
    assert r.json()["data"]["wechat_hint"]

    # 模拟微信回调（DEBUG）
    r = await client.post(f"/api/v1/debug/orders/{order['id']}/mock-wechat-paid")
    assert r.json()["data"]["wechat_paid"] == 3800

    # 完成 + 打印
    r = await client.post(f"/api/v1/orders/{order['id']}/complete", headers=h)
    assert r.json()["code"] == 0
    r = await client.post(f"/api/v1/orders/{order['id']}/print", headers=h)
    assert "【堂食】" in r.json()["data"]["ticket"] and "A01" in r.json()["data"]["ticket"]


@pytest.mark.asyncio
async def test_member_balance_first_pay(client):
    """T2-07：会员余额优先，先扣赠送再扣本金，不足微信补付。"""
    from sqlalchemy import select
    async with SessionLocal() as db:
        set_tenant_context(None)
        token = (await db.execute(select(Seat).where(Seat.name == "A01"))).scalar_one().token
        member_id = (await db.execute(select(Member).where(Member.tenant_id == 1))).scalar_one().id
    set_tenant_context(None)

    # 下单 38 元，余额 10+8=18 元 -> 余额抵 18，微信补 20
    r = await client.post("/api/v1/shop/orders", headers={"X-Tenant-Id": "1", "X-Debug-Member-Id": str(member_id)},
                          json={"order_type": "dine_in", "seat_token": token,
                                "items": [{"product_id": 1, "quantity": 2}, {"product_id": 3, "quantity": 1}]})
    order = r.json()["data"]

    r = await client.post(f"/api/v1/shop/orders/{order['id']}/pay",
                          headers={"X-Tenant-Id": "1", "X-Debug-Member-Id": str(member_id)})
    data = r.json()["data"]
    assert data["balance_paid"] == 1800 and data["status"] == "pending_pay"

    # 余额分账校验：赠送 800 全扣，本金扣 1000
    async with SessionLocal() as db:
        set_tenant_context(None)
        m = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one()
        assert m.balance_bonus == 0 and m.balance_principal == 0

    # 微信补付 20 元
    r = await client.post(f"/api/v1/debug/orders/{order['id']}/mock-wechat-paid")
    assert r.json()["data"]["wechat_paid"] == 2000

    # 退款：余额按相反口径退回（先退本金）
    h = await _owner_headers(client)
    r = await client.post(f"/api/v1/orders/{order['id']}/refund", headers=h)
    assert r.json()["code"] == 0
    async with SessionLocal() as db:
        set_tenant_context(None)
        m = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one()
        assert m.balance_principal == 1000 and m.balance_bonus == 800
    set_tenant_context(None)


@pytest.mark.asyncio
async def test_order_type_filter(client):
    """T2-09：订单列表 order_type 筛选 + 打包小票标识。"""
    h = await _owner_headers(client)
    mt = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {mt}", "X-Tenant-Id": "1"}
    # 两笔打包订单（会员下单）
    for _ in range(2):
        r = await client.post("/api/v1/shop/orders", headers=MH,
                              json={"order_type": "takeaway", "items": [{"product_id": 2, "quantity": 1}]})
        oid = r.json()["data"]["id"]
        await client.post(f"/api/v1/shop/orders/{oid}/pay", headers=MH)
        await client.post(f"/api/v1/debug/orders/{oid}/mock-wechat-paid")
        await client.post(f"/api/v1/orders/{oid}/print", headers=h)

    r = await client.get("/api/v1/orders", params={"order_type": "takeaway"}, headers=h)
    assert r.json()["data"]["total"] == 2

    r = await client.get("/api/v1/orders", params={"order_type": "dine_in"}, headers=h)
    assert r.json()["data"]["total"] == 0

    # 打包小票带【打包】标识（T2-08）
    ticket = (await client.post("/api/v1/orders/1/print", headers=h)).json()["data"]["ticket"]
    assert "【打包】" in ticket
