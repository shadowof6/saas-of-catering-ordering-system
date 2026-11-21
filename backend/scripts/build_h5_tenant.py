"""按商家构建 H5 网页版（方案B：一商一部署）。

用法：
    cd /d D:\\saas\\backend
    D:\\anaconda\\python.exe scripts\\build_h5_tenant.py <tenant_id> [more_ids...]

每个商家构建时自动：
1. manifest.json 的 h5.router.base 设为 /h5/{tid}/（资源前缀正确）
2. 注入 VITE_TENANT_ID={tid}（应用内商家身份）
3. 输出到 dist/build/h5-{tid}/
4. 还原 manifest.json（不影响其他构建）

构建后由后端自动挂载为 http://localhost:8000/h5/{tid}/
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

MINIAPP = Path(__file__).resolve().parents[2] / "miniapps" / "customer"
MANIFEST = MINIAPP / "src" / "manifest.json"


def build_one(tid: int) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest.setdefault("h5", {}).setdefault("router", {})["base"] = f"/h5/{tid}/"
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    env = os.environ.copy()
    env["UNI_OUTPUT_DIR"] = str(MINIAPP / "dist" / "build" / f"h5-{tid}")
    env["VITE_TENANT_ID"] = str(tid)
    env["NODE_ENV"] = "production"

    print(f"[build] 商家{tid} -> dist/build/h5-{tid}")
    result = subprocess.run(
        ["npm.cmd", "run", "build:h5"],
        cwd=str(MINIAPP), env=env, capture_output=True, text=True,
    )
    lines = [l for l in ((result.stdout or "") + (result.stderr or "")).splitlines() if l.strip()]
    print("        ", lines[-1] if lines else "(无输出)")
    if result.returncode != 0:
        print("\n".join(lines[-20:]))
        sys.exit(f"商家{tid} 构建失败")

    # 还原 manifest 的 base（避免影响其他构建流程）
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["h5"]["router"]["base"] = "/h5/"
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main(tids: list[int]) -> None:
    for tid in tids:
        build_one(tid)
    print("\n[OK] 全部构建完成。重启后端后自动挂载：")
    for tid in tids:
        print(f"  商家{tid}: http://localhost:8000/h5/{tid}/")


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1])
