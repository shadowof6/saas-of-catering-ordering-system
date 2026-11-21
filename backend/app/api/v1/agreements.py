"""协议正文接口（T8-02）：隐私协议（顾客端公开）、商家入驻协议（平台端）。"""
from __future__ import annotations

from fastapi import APIRouter

from app.core.exceptions import ok
from app.services.agreements import MERCHANT_AGREEMENT, PRIVACY_AGREEMENT

router = APIRouter()


@router.get("/privacy")
async def privacy_agreement() -> dict:
    """顾客端隐私协议全文（注册/授权页面展示，公开访问）。"""
    return ok(data={"title": "隐私协议", "content": PRIVACY_AGREEMENT})


@router.get("/merchant")
async def merchant_agreement() -> dict:
    """商家入驻协议全文（平台开通商家页面展示）。"""
    return ok(data={"title": "商家入驻协议", "content": MERCHANT_AGREEMENT})
