"""健康检查：应用 + 数据库 + Redis。"""
from __future__ import annotations

from sqlalchemy import text

from app.core.exceptions import ok
from app.core.redis import ping as redis_ping
from app.db.session import SessionLocal

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    db_ok = True
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return ok(data={"db": db_ok, "redis": await redis_ping()})
