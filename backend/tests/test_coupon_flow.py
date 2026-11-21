"""阶段四冒烟测试：赠券 → 签到 → 选类型 → 三层校验核销 → 人工积分发放。"""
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
from app.models.activity import Coupon, CouponTemplate, CouponType
from app.models.activity_group import ActivityGroup
from app.models.member import Member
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
        db.add(__import__("app.models.tenant", fromlist=["StoreConfig"]).StoreConfig(tenant_id=1, is_activity_enable=True))
        db.add(MerchantUser(tenant_id=1, username="owner_a", password_hash=hash_password("password123"), role=Role.MERCHANT_OWNER.value))
        db.add(ActivityGroup(tenant_id=1, name="主舞台组"))
        db.add(Seat(tenant_id=1, kind="dining", seq=1, name="A01"))                              # 堂食
        db.add(Seat(tenant_id=1, kind="activity", seq=1, name="活动1号", group_id=1))               # 活动区
        db.add(Member(tenant_id=1, nickname="会员甲", balance_principal=50000))
        db.add(Member(tenant_id=1, nickname="会员乙"))
        db.add(CouponType(tenant_id=1, type_name="A活动券"))
        db.add(CouponType(tenant_id=1, type_name="B活动券"))
        db.add(CouponTemplate(tenant_id=1, name="买一送一券", coupon_type_id=1, validity_type="after_days", after_days=7))
        db.add(CouponTemplate(tenant_id=1, name="B券模板", coupon_type_id=2, validity_type="after_days", after_days=7))
        db.add(CouponTemplate(tenant_id=1, name="已过期模板", coupon_type_id=1, validity_type="fixed",
                              fixed_start=datetime.now() - timedelta(days=2), fixed_end=datetime.now() - timedelta(days=1)))
        db.add(Category(tenant_id=1, name="饮品"))
        db.add(Product(tenant_id=1, category_id=1, name="奶茶", price=1500,
                       gift_coupon_template_id=1, gift_coupon_count=1))
        await db.commit()

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _owner_headers(client) -> dict:
    r = await client.post("/api/v1/auth/login", json={"username": "owner_a", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def _member_token(client, member_id: int) -> str:
    """为指定会员签发顾客 token（走 debug 登录可能新建会员，这里直接查库造 openid）。"""
    from sqlalchemy import select

    from app.core.security import create_token
    async with SessionLocal() as db:
        set_ctx_none()
        member = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one()
        member.openid = f"debug-open-{member_id}"
        await db.commit()
        set_ctx_none()
    r = await client.post("/api/v1/shop/auth/login",
                          json={"debug_openid": f"open-{member_id}", "privacy_agreed": True},
                          headers={"X-Tenant-Id": "1"})
    return r.json()["data"]["token"]


def set_ctx_none():
    from app.core.tenant_context import set_tenant_context
    set_tenant_context(None)


@pytest.mark.asyncio
async def test_full_coupon_flow(client):
    """主链路：会员签到 → 店长选类型 → 核销 → 人工发积分。"""
    OH = await _owner_headers(client)
    token = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}

    # 会员扫活动区坐席码签到
    async with SessionLocal() as db:
        set_ctx_none()
        from sqlalchemy import select
        seat = (await db.execute(select(Seat).where(Seat.name == "活动1号"))).scalar_one()
        activity_token = seat.token
    set_ctx_none()
    r = await client.post("/api/v1/shop/check-in", json={"seat_token": activity_token}, headers=MH)
    assert r.status_code == 200, r.text

    # 堂食码签到被拦截
    async with SessionLocal() as db:
        set_ctx_none()
        from sqlalchemy import select
        dining_token = (await db.execute(select(Seat).where(Seat.name == "A01"))).scalar_one().token
    set_ctx_none()
    r = await client.post("/api/v1/shop/check-in", json={"seat_token": dining_token}, headers=MH)
    assert r.json()["code"] == "NOT_ACTIVITY_SEAT"

    # 未选类型时核销被拦截
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": "X"}, headers=OH)
    assert r.json()["code"] == "NO_VERIFY_SESSION"

    # 选定 A 活动券类型
    r = await client.post("/api/v1/verify/session", json={"coupon_type_id": 1}, headers=OH)
    assert r.json()["data"]["current_type_id"] == 1

    # 手动给会员补发一张 A 券
    r = await client.post("/api/v1/verify/reissue", json={"member_id": 1, "template_id": 1}, headers=OH)
    coupon_no = r.json()["data"]["coupon_no"]

    # 核销成功（三层校验通过）
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": coupon_no}, headers=OH)
    assert r.status_code == 200, r.text
    coupon_id = r.json()["data"]["coupon_id"]

    # 人工发放积分 50（核销后不自动发）
    r = await client.post("/api/v1/verify/grant-points",
                          json={"coupon_id": coupon_id, "points": 50, "remark": "现场奖励"}, headers=OH)
    assert r.status_code == 200, r.text

    # 重复发放被拦截
    r = await client.post("/api/v1/verify/grant-points",
                          json={"coupon_id": coupon_id, "points": 50, "remark": "重复"}, headers=OH)
    assert r.json()["code"] == "POINTS_ALREADY_GRANTED"

    # 会员积分明细可见
    flows = (await client.get("/api/v1/shop/points/flows", headers=MH)).json()["data"]
    assert flows["points"] == 50 and flows["items"][0]["scene"] == "manual_grant"

    # 核销记录
    records = (await client.get("/api/v1/verify/records", headers=OH)).json()["data"]
    assert records[0]["coupon_no"] == coupon_no and records[0]["points_granted"] is True


@pytest.mark.asyncio
async def test_redeem_guards(client):
    """三层校验守卫：类型不符拦截 / 无签到拦截 / 过期券拦截 / 已核销拦截。"""
    OH = await _owner_headers(client)
    await client.post("/api/v1/verify/session", json={"coupon_type_id": 1}, headers=OH)

    token1 = await _member_token(client, 1)
    MH1 = {"Authorization": f"Bearer {token1}", "X-Tenant-Id": "1"}
    token2 = await _member_token(client, 2)  # 会员乙不签到
    MH2 = {"Authorization": f"Bearer {token2}", "X-Tenant-Id": "1"}

    async with SessionLocal() as db:
        set_ctx_none()
        from sqlalchemy import select
        seat = (await db.execute(select(Seat).where(Seat.name == "活动1号"))).scalar_one()
        activity_token = seat.token
    set_ctx_none()
    await client.post("/api/v1/shop/check-in", json={"seat_token": activity_token}, headers=MH1)

    # 各发一张券
    no_a = (await client.post("/api/v1/verify/reissue", json={"member_id": 1, "template_id": 1}, headers=OH)).json()["data"]["coupon_no"]
    no_b = (await client.post("/api/v1/verify/reissue", json={"member_id": 1, "template_id": 2}, headers=OH)).json()["data"]["coupon_no"]
    no_b2 = (await client.post("/api/v1/verify/reissue", json={"member_id": 2, "template_id": 1}, headers=OH)).json()["data"]["coupon_no"]

    # ③ 类型不符：B 券 vs 当前选定 A -> 拦截
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": no_b}, headers=OH)
    assert r.json()["code"] == "COUPON_TYPE_MISMATCH"

    # ② 无有效签到：会员乙的 A 券 -> 拦截
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": no_b2}, headers=OH)
    assert r.json()["code"] == "NO_VALID_CHECKIN"

    # 正常核销 A 券后，重复核销 -> 拦截
    await client.post("/api/v1/verify/redeem", json={"coupon_no": no_a}, headers=OH)
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": no_a}, headers=OH)
    assert r.json()["code"] == "COUPON_USED"

    # 过期券拦截
    async with SessionLocal() as db:
        set_ctx_none()
        from sqlalchemy import select
        member1 = (await db.execute(select(Member).where(Member.id == 1))).scalar_one()
        from app.services.coupon_service import issue_coupon, load_template
        expired_tpl = await load_template(db, 1, 3)  # fixed 已过期模板
        c = await issue_coupon(db, tenant_id=1, template=expired_tpl, member=member1, source="manual")
        await db.commit()  # issue_coupon 只 flush，需显式提交
        expired_no = c.coupon_no
        assert c.status == "unused"
    set_ctx_none()
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": expired_no}, headers=OH)
    assert r.json()["code"] == "COUPON_EXPIRED"

    # 未使用券可作废；作废后不可核销
    no_c = (await client.post("/api/v1/verify/reissue", json={"member_id": 1, "template_id": 1}, headers=OH)).json()["data"]["coupon_no"]
    coupons = (await client.get("/api/v1/coupons", params={"coupon_no": no_c}, headers=OH)).json()["data"]
    await client.post("/api/v1/coupons/void", json={"coupon_id": coupons[0]["id"]}, headers=OH)
    r = await client.post("/api/v1/verify/redeem", json={"coupon_no": no_c}, headers=OH)
    assert r.json()["code"] == "COUPON_VOIDED"


@pytest.mark.asyncio
async def test_gift_coupon_on_order_complete(client):
    """T4-05：订单完成自动赠券（单品配置）；游客订单不赠券。"""
    OH = await _owner_headers(client)
    token = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}

    # 会员下单（余额足够，全额余额支付）
    r = await client.post("/api/v1/shop/orders", headers=MH,
                          json={"order_type": "takeaway", "items": [{"product_id": 1, "quantity": 1}]})
    order_id = r.json()["data"]["id"]
    await client.post(f"/api/v1/shop/orders/{order_id}/pay", headers=MH)
    r = await client.post(f"/api/v1/orders/{order_id}/complete", headers=OH)
    assert len(r.json()["data"]["gift_coupons"]) == 1  # 赠 1 张 A 券

    # 会员券中心可见「未使用」
    coupons = (await client.get("/api/v1/shop/coupons", headers=MH)).json()["data"]
    assert any(c["status"] == "unused" for c in coupons)

    # 游客订单完成不赠券（赠券只发给会员，需求 §4.1.1）
    r = await client.post("/api/v1/shop/orders", headers={"X-Tenant-Id": "1"},
                          json={"order_type": "takeaway", "items": [{"product_id": 1, "quantity": 1}]})
    guest_order = r.json()["data"]["id"]
    await client.post(f"/api/v1/shop/orders/{guest_order}/pay", headers={"X-Tenant-Id": "1"})
    await client.post(f"/api/v1/debug/orders/{guest_order}/mock-wechat-paid")
    r = await client.post(f"/api/v1/orders/{guest_order}/complete", headers=OH)
    assert r.json()["data"]["gift_coupons"] == []
    # 老会员（会员乙）下单得券路径仍正常
    m2 = await _member_token(client, 2)
    MH2 = {"Authorization": f"Bearer {m2}", "X-Tenant-Id": "1"}
    # 会员乙购买珍珠奶茶（配了赠券）→ 完成后赠券归属会员乙
    r = await client.post("/api/v1/shop/orders", headers=MH2,
                          json={"order_type": "takeaway", "items": [{"product_id": 1, "quantity": 1}]})
    oid = r.json()["data"]["id"]
    await client.post(f"/api/v1/shop/orders/{oid}/pay", headers=MH2)
    await client.post(f"/api/v1/debug/orders/{oid}/mock-wechat-paid")
    r = await client.post(f"/api/v1/orders/{oid}/complete", headers=OH)
    assert len(r.json()["data"]["gift_coupons"]) == 1
    coupons2 = (await client.get("/api/v1/shop/coupons", headers=MH2)).json()["data"]
    assert any(c["status"] == "unused" for c in coupons2)  # 券归属下单会员本人


@pytest.mark.asyncio
async def test_checkin_overwrite(client):
    """T4-02：重复签到覆盖刷新（仅一条记录，时间更新）。"""
    from sqlalchemy import func, select

    token = await _member_token(client, 1)
    MH = {"Authorization": f"Bearer {token}", "X-Tenant-Id": "1"}
    async with SessionLocal() as db:
        set_ctx_none()
        seat = (await db.execute(select(Seat).where(Seat.name == "活动1号"))).scalar_one()
        activity_token = seat.token
    set_ctx_none()

    await client.post("/api/v1/shop/check-in", json={"seat_token": activity_token}, headers=MH)
    await asyncio_sleep_short()
    r = await client.post("/api/v1/shop/check-in", json={"seat_token": activity_token}, headers=MH)
    assert r.status_code == 200

    async with SessionLocal() as db:
        set_ctx_none()
        count = (await db.execute(
            select(func.count()).select_from(
                __import__("app.models.activity", fromlist=["CheckInRecord"]).CheckInRecord
            )
        )).scalar()
        assert count == 1  # 覆盖式，仅一条
    set_ctx_none()


async def asyncio_sleep_short():
    await __import__("asyncio").sleep(0.01)
