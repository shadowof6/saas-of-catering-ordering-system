"""操作日志查询接口（T0-06）：平台管理员看全部，商家店长看本租户。"""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_context
from app.core.constants import Role
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.operation_log import OperationLog

router = APIRouter()


@router.get("")
async def list_logs(
    ctx: TenantContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if ctx.role == Role.PLATFORM_ADMIN:
        query = select(OperationLog).order_by(OperationLog.id.desc()).limit(200)
    elif ctx.role == Role.MERCHANT_OWNER:
        # 商家数据：tenant_id 为可空业务列（非 TenantBase），手动按租户过滤
        query = (
            select(OperationLog)
            .where(OperationLog.tenant_id == ctx.tenant_id)
            .order_by(OperationLog.id.desc())
            .limit(200)
        )
    else:
        raise BizError(code="FORBIDDEN", message="无权限查看日志", http_status=403)

    logs = (await db.execute(query)).scalars().all()
    return ok(data=[
        {
            "id": log.id,
            "tenant_id": log.tenant_id,
            "action": log.action,
            "operator_name": log.operator_name,
            "role": log.role,
            "target_type": log.target_type,
            "target_id": log.target_id,
            "detail": log.detail,
            "client_ip": log.client_ip,
            "create_time": log.create_time.isoformat() if log.create_time else None,
        }
        for log in logs
    ])

@router.get("/export")
async def export_logs(
    ctx: TenantContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """操作日志导出 CSV（T8-03）：平台看全部，店长看本租户。"""
    import csv

    from fastapi.responses import StreamingResponse

    if ctx.role == Role.PLATFORM_ADMIN:
        query = select(OperationLog).order_by(OperationLog.id.desc()).limit(5000)
    elif ctx.role == Role.MERCHANT_OWNER:
        query = (
            select(OperationLog)
            .where(OperationLog.tenant_id == ctx.tenant_id)
            .order_by(OperationLog.id.desc())
            .limit(5000)
        )
    else:
        raise BizError(code="FORBIDDEN", message="无权限导出日志", http_status=403)
    logs = (await db.execute(query)).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "租户ID", "动作", "操作人", "角色", "对象类型", "对象ID", "详情", "IP", "时间"])
    for log in logs:
        writer.writerow([
            log.id, log.tenant_id or "", log.action, log.operator_name, log.role,
            log.target_type, log.target_id, log.detail, log.client_ip,
            log.create_time.isoformat() if log.create_time else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter(["\ufeff" + buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=operation_logs.csv"},
    )
