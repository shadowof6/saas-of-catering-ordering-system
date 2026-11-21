"""手机号身份模型测试：一个手机号 = 一个会员（绑定拒绝重复 + 手机号登录/注册）。"""
from __future__ import annotations

import os
from datetime import datetime

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6399/9"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal
from app.models.member import Member
from app.models.tenant import Tenant


@pytest_asyncio.fixture
async def client():
    from app.main import app as fastapi_app

    async with SessionLocal() as db:
        conn = await db.connection()
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        db.add(Tenant(id=1, name="测试店", is_enabled=True))
        # 已有会员：绑定了 13800001111，有资产
        db.add(Member(tenant_id=1, nickname="老会员", phone="13800001111", openid="debug-old",
                      points=500, balance_principal=10000, register_time=datetime.now()))
        await db.commit()

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(client, openid):
    r = await client.post("/api/v1/shop/auth/login",
                          json={"debug_openid": openid, "privacy_agreed": True},
                          headers={"X-Tenant-Id": "1"})
    return r.json()["data"]


@pytest.mark.asyncio
async def test_bind_duplicate_phone_rejected(client):
    """绑定已被其他会员绑定的手机号 → 拒绝（一个手机号 = 一个会员）。"""
    new = await _login(client, "newdev")
    NH = {"Authorization": f"Bearer {new['token']}", "X-Tenant-Id": "1"}
    r = await client.post("/api/v1/shop/auth/bind-phone",
                          json={"phone": "13800001111", "sms_code": "123456"}, headers=NH)
    assert r.json()["code"] == "PHONE_ALREADY_BOUND"
    assert "手机号登录" in r.json()["message"]


@pytest.mark.asyncio
async def test_phone_login_existing_member(client):
    """手机号登录：老会员凭手机号+验证码登录，资产不丢。"""
    r = await client.post("/api/v1/shop/auth/phone-login",
                          json={"phone": "13800001111", "sms_code": "123456"},
                          headers={"X-Tenant-Id": "1"})
    assert r.status_code == 200, r.text
    token = r.json()["data"]["token"]
    MH = {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}
    me = (await client.get("/api/v1/shop/member/me", headers=MH)).json()["data"]
    assert me["points"] == 500 and me["balance"] == 10000  # 老账号资产原封不动


@pytest.mark.asyncio
async def test_phone_login_registers_new_member(client):
    """手机号登录：未注册的手机号 → 注册新会员（新人资格开启）。"""
    r = await client.post("/api/v1/shop/auth/phone-login",
                          json={"phone": "13900002222", "sms_code": "123456"},
                          headers={"X-Tenant-Id": "1"})
    data = r.json()["data"]
    assert data["member_id"]
    MH = {"Authorization": f"Bearer {data['token']}", "X-Tenant-Id": "1"}
    me = (await client.get("/api/v1/shop/member/me", headers=MH)).json()["data"]
    assert me["phone"] == "13900002222" and me["register_time"] is not None
    # 再登录一次 → 同一会员（不重复创建）
    again = (await client.post("/api/v1/shop/auth/phone-login",
                               json={"phone": "13900002222", "sms_code": "123456"},
                               headers={"X-Tenant-Id": "1"})).json()["data"]
    assert again["member_id"] == data["member_id"]
