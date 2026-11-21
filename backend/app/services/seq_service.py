"""商家内展示序号（编号从 1 起）。

设计：主键 id 全局自增（数据层唯一标识），seq 为「商家内展示编号」：
- 创建时取本商家当前最大 seq + 1，删除不复用（编号稳定）；
- (tenant_id, seq) 唯一约束防并发重复；
- 展示层（后台/小票/顾客端）一律显示 seq，避免商家看到全局 ID。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def next_seq(db: AsyncSession, model, tenant_id: int, **filters) -> int:
    """取指定模型在租户内（可按维度过滤）的下一个序号。并发冲突由唯一约束兜底。

    filters 示例：next_seq(db, Seat, tenant_id, kind="activity") -> 活动区坐席独立编号
    """
    query = select(func.max(model.seq)).where(model.tenant_id == tenant_id)
    for col, value in filters.items():
        query = query.where(getattr(model, col) == value)
    current = (await db.execute(query)).scalar()
    return (current or 0) + 1
