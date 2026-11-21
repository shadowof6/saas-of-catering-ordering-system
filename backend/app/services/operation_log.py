"""操作日志服务（T0-06）。

两种用法：
1. 代码内显式调用 ``record_operation``；
2. 路由依赖 ``AuditLog("action.code")`` 自动记录（含请求参数摘要）。
"""
from __future__ import annotations

import json
from typing import Any, Callable, Optional

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_context
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.operation_log import OperationLog


async def record_operation(
    db: AsyncSession,
    *,
    ctx: Optional[TenantContext],
    action: str,
    target_type: str = "",
    target_id: Any = "",
    detail: Optional[dict] = None,
    client_ip: str = "",
) -> None:
    """写一条操作日志（永久留存）。失败不阻断业务。"""
    try:
        log = OperationLog(
            tenant_id=ctx.tenant_id if ctx else None,
            operator_id=ctx.user_id if ctx else None,
            operator_name=str(ctx.user_id) if ctx else "",
            role=ctx.role.value if ctx else "",
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            detail=json.dumps(detail or {}, ensure_ascii=False, default=str),
            client_ip=client_ip,
        )
        db.add(log)
        await db.commit()
    except Exception:  # noqa: BLE001 日志写入失败不影响主流程
        await db.rollback()


def AuditLog(action: str, target_type: str = "") -> Callable:
    """路由依赖：自动记录请求方法、路径、查询参数与操作人。

    用法：``@router.post("/x", dependencies=[Depends(AuditLog("store.switch_activity"))])``
    """

    async def _dependency(
        request: Request,
        ctx: TenantContext = Depends(get_current_context),
        db: AsyncSession = Depends(get_db),
    ) -> None:
        await record_operation(
            db,
            ctx=ctx,
            action=action,
            target_type=target_type,
            detail={
                "method": request.method,
                "path": request.url.path,
                "query": str(request.query_params),
            },
            client_ip=request.client.host if request.client else "",
        )

    return _dependency
