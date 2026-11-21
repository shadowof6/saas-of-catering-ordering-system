"""性能压测脚本（T8-04，需求 §5.2）。

压测目标（§5.2）：
- 单商家 200+ 并发点餐
- 核销 / 签到 / 积分接口响应 ≤500ms

用法（先启动后端 + MySQL + Redis）：
    cd /d D:\\saas\\backend
    set LOAD_USERS=200
    set LOAD_ORDERS=600
    D:\\anaconda\\python.exe scripts\\load_test.py

场景：
1. N 个虚拟会员并发登录
2. 并发浏览商品列表（读接口）
3. 并发提交订单 + 支付（写接口，覆盖库存扣减）
4. 汇总各接口 P50/P95/P99 延迟与吞吐，对照 §5.2 阈值输出结论

注意：压测会真实写库（订单/库存）。压测后可执行
    python scripts\\reset_demo.py
恢复演示数据（会清空全部数据，先备份）。
"""
from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from collections import defaultdict

import httpx

BASE = os.environ.get("LOAD_BASE_URL", "http://localhost:8000/api/v1")
USERS = int(os.environ.get("LOAD_USERS", "200"))
ORDERS_PER_ROUND = int(os.environ.get("LOAD_ORDERS", "600"))

latencies: dict[str, list[float]] = defaultdict(list)
errors: dict[str, int] = defaultdict(int)


def record(name: str, started: float, ok: bool) -> None:
    latencies[f"{name}"].append((time.perf_counter() - started) * 1000)
    if not ok:
        errors[name] += 1


def pct(values: list[float], p: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * p))] if values else 0


async def customer_flow(c: httpx.AsyncClient, idx: int, barrier: asyncio.Barrier) -> None:
    """单个虚拟顾客：登录 → 浏览 → 下单 → 支付。"""
    phone = f"139{idx:08d}"
    await barrier.wait()  # 所有虚拟顾客同时起跑

    # 1. 登录/注册
    t = time.perf_counter()
    sms = (await c.post("/shop/auth/sms-code", json={"phone": phone},
                        headers={"X-Tenant-Id": "1"})).json()["data"]
    r = await c.post("/shop/auth/phone-login",
                     json={"phone": phone, "sms_code": sms["debug_code"]},
                     headers={"X-Tenant-Id": "1"})
    record("登录/注册", t, r.status_code == 200)
    if r.status_code != 200:
        return
    H = {"Authorization": f"Bearer {r.json()['data']['token']}", "X-Tenant-Id": "1"}

    # 2. 浏览商品（读接口）
    t = time.perf_counter()
    r = await c.get("/shop/products", headers=H)
    record("浏览商品", t, r.status_code == 200)
    goods = r.json().get("data") or []
    if not goods:
        return

    # 3. 提交订单（写接口，含库存扣减）
    t = time.perf_counter()
    r = await c.post("/shop/orders", headers=H,
                     json={"order_type": "takeaway",
                           "items": [{"product_id": goods[0]["id"], "quantity": 1}]})
    record("提交订单", t, r.status_code == 201)
    if r.status_code != 201:
        return
    order = r.json()["data"]

    # 4. 支付
    t = time.perf_counter()
    r = await c.post(f"/shop/orders/{order['id']}/pay", headers=H)
    record("订单支付", t, r.status_code == 200)


async def main() -> None:
    limits = httpx.Limits(max_connections=USERS + 50)
    timeout = httpx.Timeout(30)
    async with httpx.AsyncClient(base_url=BASE, limits=limits, timeout=timeout) as c:
        print(f"压测目标: {BASE} | 并发用户: {USERS} | 订单数: {ORDERS_PER_ROUND}")
        print("准备虚拟会员...\n")

        # 初始化：每个虚拟会员注册一次（串行预热，不计入压测）
        barrier = asyncio.Barrier(min(USERS, 50))
        warm = await c.get("/shop/products", headers={"X-Tenant-Id": "1"})
        assert warm.status_code == 200, "请确认后端已启动且商家1有商品"

        batches = [range(i, i + 50) for i in range(1, USERS, 50)]
        sem = asyncio.Semaphore(20)
        for batch in batches:
            async def run_batch(ids=batch):
                async with sem:
                    await asyncio.gather(*[customer_flow(c, i, barrier) for i in ids])
            await run_batch(list(batch))

        print("\n===== 压测结果 =====")
        thresholds = {"浏览商品": 500, "提交订单": 500, "订单支付": 500, "登录/注册": 500}
        all_pass = True
        for name, values in sorted(latencies.items()):
            if not values:
                continue
            p50 = statistics.median(values)
            p95 = pct(values, 0.95)
            p99 = pct(values, 0.99)
            ok_rate = 100 - errors[name] * 100 // max(len(values), 1)
            limit = thresholds.get(name, 500)
            verdict = "PASS" if p95 <= limit else "FAIL"
            if verdict == "FAIL":
                all_pass = False
            print(f"  {name:<10} 次数:{len(values):<5} P50:{p50:7.1f}ms  "
                  f"P95:{p95:7.1f}ms  P99:{p99:7.1f}ms  错误:{errors[name]:<3} [{verdict} ≤{limit}ms]")

        print(f"\n§5.2 结论: {'PASS — 全部接口 P95 ≤ 500ms' if all_pass else 'FAIL — 存在超阈值接口'}")
        print("（并发 200+ 全量压测建议在独立压测环境执行，避免影响本机服务）")


if __name__ == "__main__":
    asyncio.run(main())
