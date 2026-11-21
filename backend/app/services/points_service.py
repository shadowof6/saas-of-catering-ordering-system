"""积分服务（T3-02 手动调整 / T3-04 期初迁移 / T6-01 流水）。

红线（需求 §11）：积分 100% 人工手动发放/扣减，系统无任何自动积分逻辑。
所有变动必须写 PointsFlow 流水；期初迁移按手机号自动认领。
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.models.member import Member
from app.models.member_ext import InitialPoints, PointsFlow

SCENE_MANUAL_GRANT = "manual_grant"
SCENE_MANUAL_DEDUCT = "manual_deduct"
SCENE_INITIAL_MIGRATION = "initial_migration"


async def record_points(
    db: AsyncSession,
    *,
    member: Member,
    delta: int,
    scene: str,
    remark: str = "",
    operator_id: Optional[int] = None,
) -> int:
    """调整积分并写流水（唯一入口，保证流水与余额一致）。"""
    if delta == 0:
        raise BizError(code="POINTS_DELTA_ZERO", message="积分变动值不能为 0")
    if delta < 0 and member.points + delta < 0:
        raise BizError(code="POINTS_NOT_ENOUGH", message="该会员积分不足，无法扣减")

    member.points += delta
    db.add(PointsFlow(
        tenant_id=member.tenant_id,
        member_id=member.id,
        delta=delta,
        balance_after=member.points,
        scene=scene,
        remark=remark[:256],
        operator_id=operator_id,
    ))
    await db.commit()
    return member.points


async def claim_initial_points(db: AsyncSession, *, member: Member) -> int:
    """绑定手机号后自动认领期初积分（T3-04）。

    返回本次认领的积分数量（0 表示无待认领数据）。
    """
    initial = (
        await db.execute(
            select(InitialPoints).where(
                InitialPoints.tenant_id == member.tenant_id,
                InitialPoints.phone == member.phone,
                InitialPoints.claimed_status == "pending",
            )
        )
    ).scalars().all()
    if not initial:
        return 0

    total = sum(row.points for row in initial)
    for row in initial:
        row.claimed_status = "claimed"
        row.claimed_member_id = member.id
        row.claim_time = datetime.now()
        db.add(PointsFlow(
            tenant_id=member.tenant_id,
            member_id=member.id,
            delta=row.points,
            balance_after=0,  # 下面统一修正
            scene=SCENE_INITIAL_MIGRATION,
            remark=f"期初积分迁移认领（来源记录 #{row.id}）",
        ))
    # 先入账再修正流水余额快照
    member.points += total
    await db.flush()
    flows = (
        await db.execute(
            select(PointsFlow).where(
                PointsFlow.member_id == member.id,
                PointsFlow.scene == SCENE_INITIAL_MIGRATION,
            ).order_by(PointsFlow.id.desc()).limit(len(initial))
        )
    ).scalars().all()
    running = member.points
    for flow in flows:  # 按倒序逐条回填 after 值
        flow.balance_after = running
        running -= flow.delta
    await db.commit()
    return total


async def import_initial_points(
    db: AsyncSession, *, tenant_id: int, rows: List[dict]
) -> dict:
    """期初积分批量导入（手机号唯一）：已存在则更新未认领的积分值。

    rows: [{phone, points, remark}]，错误行汇总返回。
    """
    created, updated, errors = 0, 0, []
    for no, row in enumerate(rows, start=1):
        phone = str(row.get("phone") or "").strip()
        try:
            points = int(row.get("points") or 0)
            if not phone.isdigit() or len(phone) != 11:
                raise ValueError("手机号格式错误")
            if points <= 0:
                raise ValueError("期初积分必须为正数")
        except (ValueError, TypeError) as e:
            errors.append({"line": no, "reason": str(e)})
            continue

        existing = (
            await db.execute(
                select(InitialPoints).where(
                    InitialPoints.tenant_id == tenant_id, InitialPoints.phone == phone
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            from app.services.seq_service import next_seq
            db.add(InitialPoints(
                tenant_id=tenant_id, phone=phone, points=points,
                seq=await next_seq(db, InitialPoints, tenant_id),
                remark=str(row.get("remark") or "")[:256],
            ))
            # 同批次同手机号可能重复出现，立即 flush 使唯一约束/后续查询可见
            await db.flush()
            created += 1
        elif existing.claimed_status == "pending":
            existing.points = points
            updated += 1
        else:
            errors.append({"line": no, "reason": f"{phone} 已被会员认领，不可覆盖"})
    await db.commit()
    return {"created": created, "updated": updated, "errors": errors}
