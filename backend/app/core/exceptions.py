"""统一业务异常与响应模型。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException, status


class BizError(HTTPException):
    """业务异常：携带稳定的 code 供前端/小程序处理。"""

    def __init__(self, code: str, message: str, http_status: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(status_code=http_status, detail=message)
        self.code = code
        self.message = message


class TenantForbidden(BizError):
    """跨租户访问 / 数据不存在（对外统一模糊化，防租户探测）。"""

    def __init__(self, message: str = "资源不存在或无权访问"):
        super().__init__(code="TENANT_FORBIDDEN", message=message, http_status=status.HTTP_403_FORBIDDEN)


def ok(data: Any = None, message: str = "ok") -> Dict[str, Any]:
    """统一响应包装：{code, message, data}。"""
    return {"code": 0, "message": message, "data": data}
