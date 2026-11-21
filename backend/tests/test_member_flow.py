"""阶段三冒烟测试：会员登录/绑手机/期初认领/储值/积分人工调整。"""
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
from app.db.base import Base
from app.db.session import SessionLocal
from app.models.member_ext import InitialPoints, RechargePackage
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
        db.add(MerchantUser(tenant_id=1, username="owner_a", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value))
        db.add(RechargePackage(tenant_id=1, name="充100送20", price=10000, bonus=2000))
        # 期初积分：手机号 13800000001 暂存 500 分
        db.add(InitialPoints(tenant_id=1, phone="13800000001", points=500, remark="旧系统迁移"))
        await db.commit()

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _owner_headers(client) -> dict:
    r = await client.post("/api/v1/auth/login", json={"username": "owner_a", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def _member_login(client, openid: str) -> dict:
    r = await client.post(
        "/api/v1/shop/auth/login",
        json={"debug_openid": openid, "nickname": "测试会员", "privacy_agreed": True},
        headers={"X-Tenant-Id": "1"},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


@pytest.mark.asyncio
async def test_member_register_and_privacy(client):
    """T3-01：登录需同意隐私协议；记录注册时间。"""
    r = await client.post("/api/v1/shop/auth/login",
                          json={"debug_openid": "u1", "privacy_agreed": False},
                          headers={"X-Tenant-Id": "1"})
    assert r.json()["code"] == "PRIVACY_REQUIRED"

    data = await _member_login(client, "u1")
    assert data["token"] and not data["has_phone"]

    MH = {"Authorization": f"Bearer {data['token']}", "X-Tenant-Id": "1"}
    me = (await client.get("/api/v1/shop/member/me", headers=MH)).json()["data"]
    assert me["register_time"] is not None  # 新人福利 7 天基准


@pytest.mark.asyncio
async def test_bind_phone_claims_initial_points(client):
    """T3-04：绑定手机号后自动认领期初积分，流水场景为期初迁移。"""
    data = await _member_login(client, "u2")
    MH = {"Authorization": f"Bearer {data['token']}", "X-Tenant-Id": "1"}

    # 验证码错误被拦截
    r = await client.post("/api/v1/shop/auth/bind-phone",
                          json={"phone": "13800000001", "sms_code": "000000"}, headers=MH)
    assert r.json()["code"] == "SMS_CODE_WRONG"

    # DEBUG 降级验证码 123456
    r = await client.post("/api/v1/shop/auth/bind-phone",
                          json={"phone": "13800000001", "sms_code": "123456"}, headers=MH)
    assert r.json()["data"]["initial_points_claimed"] == 500, r.text

    flows = (await client.get("/api/v1/shop/points/flows", headers=MH)).json()["data"]
    assert flows["points"] == 500
    assert flows["items"][0]["scene"] == "initial_migration"
    assert flows["items"][0]["scene_text"] == "期初迁移"


@pytest.mark.asyncio
async def test_recharge_and_balance(client):
    """T3-03：储值套餐 -> 下单 -> 入账（本金+赠送）。"""
    packages = (await client.get("/api/v1/shop/recharge/packages", headers={"X-Tenant-Id": "1"})).json()["data"]
    assert len(packages) == 1

    data = await _member_login(client, "u3")
    MH = {"Authorization": f"Bearer {data['token']}", "X-Tenant-Id": "1"}
    r = await client.post("/api/v1/shop/recharge/orders", json={"package_id": packages[0]["id"]}, headers=MH)
    rid = r.json()["data"]["recharge_id"]

    # 模拟微信支付回调 -> 入账
    r = await client.post(f"/api/v1/debug/recharge/{rid}/mock-paid")
    assert r.json()["data"]["balance"] == 12000  # 100 本金 + 20 赠送

    me = (await client.get("/api/v1/shop/member/me", headers=MH)).json()["data"]
    assert me["balance"] == 12000 and me["balance_bonus"] == 2000  # 底层分账

    # 幂等：重复回调不重复入账
    await client.post(f"/api/v1/debug/recharge/{rid}/mock-paid")
    me = (await client.get("/api/v1/shop/member/me", headers=MH)).json()["data"]
    assert me["balance"] == 12000


@pytest.mark.asyncio
async def test_manual_points_adjust(client):
    """T3-02/T6-01：积分 100% 人工调整，扣减不足拦截，备注必填。"""
    h = await _owner_headers(client)
    data = await _member_login(client, "u4")
    MH = {"Authorization": f"Bearer {data['token']}", "X-Tenant-Id": "1"}

    # 手动发放
    r = await client.post("/api/v1/members/1/points-adjust",
                          json={"delta": 100, "remark": "活动奖励"}, headers=h)
    assert r.json()["data"]["points"] == 100

    # 扣减超余额拦截
    r = await client.post("/api/v1/members/1/points-adjust",
                          json={"delta": -200, "remark": "违规扣减"}, headers=h)
    assert r.json()["code"] == "POINTS_NOT_ENOUGH"

    # 备注必填（Schema 校验）
    r = await client.post("/api/v1/members/1/points-adjust", json={"delta": 10, "remark": ""}, headers=h)
    assert r.status_code == 422

    # 正常扣减
    r = await client.post("/api/v1/members/1/points-adjust",
                          json={"delta": -30, "remark": "兑换线下礼品"}, headers=h)
    assert r.json()["data"]["points"] == 70

    flows = (await client.get("/api/v1/shop/points/flows", headers=MH)).json()["data"]["items"]
    assert [f["scene"] for f in flows] == ["manual_deduct", "manual_grant"]


@pytest.mark.asyncio
async def test_initial_points_import_rules(client):
    """T3-04：期初导入手机号唯一；已认领不可覆盖。"""
    h = await _owner_headers(client)
    r = await client.post("/api/v1/initial-points/import", headers=h, json={"rows": [
        {"phone": "13900000001", "points": 200, "remark": "导入1"},
        {"phone": "13900000001", "points": 300, "remark": "重复更新"},
        {"phone": "bad", "points": 100},  # 格式错误
        {"phone": "13800000001", "points": 999},  # 已存在 pending -> 更新
    ]})
    data = r.json()["data"]
    # 139 新建 1 条；139 重复 + 138 已存在（均 pending）各更新 1 条；bad 格式错误 1 条
    assert data["created"] == 1 and data["updated"] == 2 and len(data["errors"]) == 1
