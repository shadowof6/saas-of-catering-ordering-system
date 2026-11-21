"""阶段〇冒烟测试（sqlite 内存库，无需 MySQL/Redis 外部服务）。

覆盖：
- T0-02 多租户：跨租户查询拦截、插入自动回填 tenant_id
- T0-03 公共字段：tenant_id / create_time / update_time
- T0-04 鉴权：token 签发校验、角色拦截、跨租户 token 伪造拦截
"""
from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "redis://localhost:6399/9"  # 不存在的实例：冒烟不依赖 Redis

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.constants import Role
from app.core.security import create_token
from app.core.tenant_context import set_tenant_context
from app.db.session import SessionLocal
from app.db.base import Base
import app.models  # noqa: F401
from app.models.tenant import StoreConfig, Tenant
from app.models.user import MerchantUser
from app.core.security import hash_password


@pytest_asyncio.fixture
async def client():
    """每个测试：在当前事件循环内重建 schema + 种子数据。

    pytest-asyncio 每个测试使用独立事件循环，StaticPool 共享连接跨循环
    会被重建（内存库清空），因此 schema 与种子数据必须在测试内自建。
    """
    from app.main import app as fastapi_app
    from app.db.base import Base
    import app.models  # noqa: F401

    async with SessionLocal() as db:
        conn = await db.connection()
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        # 种子：租户 A / 租户 B 各一配置
        db.add_all([
            Tenant(name="店铺A", is_enabled=True),
            Tenant(name="店铺B", is_enabled=True),
        ])
        await db.flush()
        db.add_all([
            StoreConfig(tenant_id=1, is_activity_enable=False),
            StoreConfig(tenant_id=2, is_activity_enable=True),
            MerchantUser(tenant_id=1, username="owner_a", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value),
            MerchantUser(tenant_id=2, username="owner_b", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value),
        ])
        await db.commit()
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0


@pytest.mark.asyncio
async def test_tenant_query_isolated(client):
    """T0-02：带租户上下文查询只能看到本租户数据（TenantBase 业务表）。"""
    from sqlalchemy import select
    async with SessionLocal() as db:
        set_tenant_context(None)
        all_users = (await db.execute(select(MerchantUser))).scalars().all()
        assert len(all_users) == 2

        from app.core.tenant_context import TenantContext
        set_tenant_context(TenantContext(user_id=1, role=Role.MERCHANT_OWNER, tenant_id=1))
        mine = (await db.execute(select(MerchantUser))).scalars().all()
        assert len(mine) == 1 and mine[0].tenant_id == 1
        set_tenant_context(None)


@pytest.mark.asyncio
async def test_insert_auto_fill_tenant(client):
    """T0-02/T0-03：插入自动回填 tenant_id 与公共时间字段。"""
    from app.core.tenant_context import TenantContext
    from sqlalchemy import select
    async with SessionLocal() as db:
        set_tenant_context(TenantContext(user_id=1, role=Role.MERCHANT_OWNER, tenant_id=2))
        db.add(MerchantUser(username="auto_fill_user", password_hash="x"))  # 未写 tenant_id
        await db.commit()
        row = (await db.execute(
            select(MerchantUser).where(MerchantUser.username == "auto_fill_user")
        )).scalar_one()
        assert row.tenant_id == 2
        assert row.create_time is not None and row.update_time is not None  # T0-03
        set_tenant_context(None)


@pytest.mark.asyncio
async def test_insert_without_tenant_rejected(client):
    """T0-02：无租户上下文写租户业务表必须拒绝（防数据落错租户）。"""
    async with SessionLocal() as db:
        db.add(MerchantUser(username="orphan_user", password_hash="x"))
        with pytest.raises(ValueError):
            await db.commit()
        await db.rollback()


@pytest.mark.asyncio
async def test_auth_role_guard(client):
    """T0-04：伪造店长 token 访问平台接口被拦截。"""
    fake = create_token(user_id=1, role=Role.MERCHANT_OWNER, tenant_id=1)
    resp = await client.get(
        "/api/v1/platform/tenants", headers={"Authorization": f"Bearer {fake}"}
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_auth_unauthorized(client):
    resp = await client.get("/api/v1/store/config")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_staff_account_permission_isolation(client):
    """T1-04：店长创建服务员子账号；服务员无配置权限（403），可登录。"""
    from sqlalchemy import select
    from app.core.tenant_context import TenantContext

    async with SessionLocal() as db:
        set_tenant_context(None)
        owner_id = (
            await db.execute(select(MerchantUser).where(MerchantUser.username == "owner_a"))
        ).scalar_one().id

        # 店长真实登录拿 token
        r = await client.post("/api/v1/auth/login", json={"username": "owner_a", "password": "password123"})
        owner_token = {"Authorization": f"Bearer {r.json()['token']}"}

        # 店长创建服务员
        resp = await client.post(
            "/api/v1/accounts",
            json={"username": "staff_a", "password": "staff12345", "real_name": "服务员A", "role": "merchant_staff"},
            headers=owner_token,
        )
        assert resp.status_code == 200 and resp.json()["code"] == 0, resp.text

        # 服务员登录成功
        r = await client.post(
            "/api/v1/auth/login", json={"username": "staff_a", "password": "staff12345"}
        )
        assert r.status_code == 200 and r.json()["role"] == "merchant_staff", r.text
        staff_token = {"Authorization": f"Bearer {r.json()['token']}"}

        # 服务员访问配置类接口 -> 403
        assert (await client.get("/api/v1/store/config", headers=staff_token)).status_code == 403
        assert (await client.get("/api/v1/accounts", headers=staff_token)).status_code == 403
        # 服务员访问平台接口 -> 403
        assert (await client.get("/api/v1/platform/tenants", headers=staff_token)).status_code == 403
        # /auth/me 正常
        me = (await client.get("/api/v1/auth/me", headers=staff_token)).json()["data"]
        assert me["role"] == "merchant_staff" and me["tenant_id"] == 1

        # 店长不能停用自己
        r = await client.patch(
            f"/api/v1/accounts/{owner_id}", json={"is_enabled": False},
            headers=owner_token,
        )
        assert r.status_code == 400 and r.json()["code"] == "CANNOT_DISABLE_SELF", r.text

        # 跨租户防护：租户1店长改租户2账号 -> 404（模糊化）
        user_b = (await db.execute(select(MerchantUser).where(MerchantUser.username == "owner_b"))).scalar_one()
        r = await client.patch(
            f"/api/v1/accounts/{user_b.id}", json={"is_enabled": False},
            headers=owner_token,
        )
        assert r.status_code == 404, r.text

        set_tenant_context(None)
