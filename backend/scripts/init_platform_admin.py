"""初始化首个平台管理员账号（T0-04 seed 脚本）。

用法：python scripts/init_platform_admin.py
账号/密码取环境变量 PLATFORM_ADMIN_USERNAME / PLATFORM_ADMIN_PASSWORD（默认 admin）。
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.user import PlatformAdmin  # noqa: E402


async def main() -> None:
    # 建表（幂等）；生产用 alembic 迁移后可去掉
    import app.models  # noqa: F401
    from app.db.base import Base

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        exists = (
            await db.execute(
                select(PlatformAdmin).where(PlatformAdmin.username == settings.PLATFORM_ADMIN_USERNAME)
            )
        ).scalar_one_or_none()
        if exists:
            print(f"平台管理员已存在：{settings.PLATFORM_ADMIN_USERNAME}")
            return
        db.add(
            PlatformAdmin(
                username=settings.PLATFORM_ADMIN_USERNAME,
                password_hash=hash_password(settings.PLATFORM_ADMIN_PASSWORD),
                real_name="平台管理员",
            )
        )
        await db.commit()
        print(f"已创建平台管理员：{settings.PLATFORM_ADMIN_USERNAME}")


if __name__ == "__main__":
    asyncio.run(main())
