"""阶段〇端到端验证脚本（需服务已启动）：登录 → 开通租户 → 店长配置开关 → 权限隔离 → 日志。"""
import asyncio
import os
import sys

import httpx

BASE = "http://localhost:8000/api/v1"


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        # 1. 平台管理员登录
        r = await c.post("/auth/login", json={"username": "admin", "password": "admin123456"})
        assert r.status_code == 200, r.text
        ptoken = r.json()["token"]
        H = {"Authorization": f"Bearer {ptoken}"}
        print("1. 平台管理员登录 OK")

        # 2. 开通商家（含店长账号 + 默认门店配置）；重复运行时容忍已存在
        r = await c.post(
            "/platform/tenants",
            json={"name": "测试奶茶店", "contact_phone": "13800000000", "package_name": "年费版",
                  "owner_username": "owner1", "owner_password": "owner12345"},
            headers=H,
        )
        if r.json().get("code") not in (0, "TENANT_NAME_EXISTS"):
            raise AssertionError(r.text)
        print("2. 开通商家 OK（或已存在）")

        # 3. 店长登录
        r = await c.post("/auth/login", json={"username": "owner1", "password": "owner12345"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["role"] == "merchant_owner" and body["tenant_id"] is not None
        OT = {"Authorization": f"Bearer {body['token']}"}
        print(f"3. 店长登录 OK（tenant_id={body['tenant_id']}）")

        # 4. 门店配置默认：活动开关=关（纯点餐模式）；重复运行时容忍已开启
        r = await c.get("/store/config", headers=OT)
        print("4. 门店活动开关状态:", r.json()["data"]["is_activity_enable"])

        # 5. 店长开启活动开关
        r = await c.put("/store/config", json={"is_activity_enable": True}, headers=OT)
        assert r.json()["data"]["is_activity_enable"] is True, r.text
        print("5. 开启活动总开关 OK（已留痕）")

        # 6. 权限隔离：店长访问平台接口 -> 403；未登录 -> 401
        r = await c.get("/platform/tenants", headers=OT)
        assert r.status_code == 403, r.status_code
        r = await c.get("/store/config")
        assert r.status_code == 401, r.status_code
        print("6. 权限隔离 OK（店长 403 / 未登录 401）")

        # 7. 平台查操作日志：应包含开通与开关变更留痕
        r = await c.get("/logs", headers=H)
        actions = [log["action"] for log in r.json()["data"]]
        assert "tenant.create" in actions and "store.switch_activity" in actions, actions
        print("7. 操作日志留痕 OK:", actions)

    print("\n[PASS] 阶段〇端到端验证全部通过")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
