"""按展示顺序重新编号（编号动态跟随排序）。

规则：编号始终等于当前展示顺序（sort 升序 → 创建时间）中的位置，1..N。
触发时机：分类/分组/商品发生 创建、删除、排序调整 后自动调用。
稳定性：两次「重排」之间编号保持不变；重排后全体按新顺序刷新为 1..N。

两遍写入：先全部置为负数临时值，再写正式值——避免唯一约束
(tenant_id, seq) 在交换过程中冲突。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def renumber_by_sort(db: AsyncSession, model, tenant_id: int) -> None:
    rows = (
        await db.execute(
            select(model.id)
            .where(model.tenant_id == tenant_id)
            .order_by(model.sort, model.id)
        )
    ).scalars().all()

    # 第一遍：负数临时占位，释放所有正数编号
    for tmp, row_id in enumerate(rows, start=1):
        obj = await db.get(model, row_id)
        obj.seq = -tmp
    await db.flush()

    # 第二遍：按展示顺序写正式编号 1..N
    for seq, row_id in enumerate(rows, start=1):
        obj = await db.get(model, row_id)
        obj.seq = seq
    await db.flush()
