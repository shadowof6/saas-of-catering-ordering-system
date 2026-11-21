"""MySQL 数据库备份（mysqldump 全量 + 自动清理 7 天前的旧备份）。

用法：
    D:\\anaconda\\python.exe scripts\\backup_db.py
备份目录：backend\\backups\\（带时间戳）
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402

MYSQLDUMP = r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"
BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"
KEEP_DAYS = 7

# 从 DATABASE_URL 解析连接参数（mysql+aiomysql://user:pass@host:port/db）
url = settings.DATABASE_URL
assert url.startswith("mysql"), "仅支持 MySQL 备份"
rest = url.split("://", 1)[1]
auth_db = rest.split("@", 1)
user_pass = auth_db[0]
db_name = auth_db[1].split("/", 1)[1].split("?")[0]
user = user_pass.split(":", 1)[0]
password = user_pass.split(":", 1)[1] if ":" in user_pass else ""

BACKUP_DIR.mkdir(exist_ok=True)
ts = datetime.now().strftime("%Y%m%d_%H%M%S")
out = BACKUP_DIR / f"saas_catering_{ts}.sql"

cmd = [
    MYSQLDUMP,
    f"--password={password}",
    "--single-transaction",   # InnoDB 一致性快照，不锁表
    "--routines",
    "--default-character-set=utf8mb4",
    "-u", user,
    db_name,
]
with open(out, "w", encoding="utf-8") as f:
    subprocess.run(cmd, stdout=f, check=True)

size_kb = out.stat().st_size // 1024
print(f"[OK] 备份完成: {out} ({size_kb} KB)")

# 清理 7 天前的旧备份
cutoff = datetime.now() - timedelta(days=KEEP_DAYS)
removed = 0
for old in BACKUP_DIR.glob("saas_catering_*.sql"):
    if datetime.fromtimestamp(old.stat().st_mtime) < cutoff:
        old.unlink()
        removed += 1
if removed:
    print(f"[OK] 已清理 {removed} 个过期备份（保留最近 {KEEP_DAYS} 天）")
