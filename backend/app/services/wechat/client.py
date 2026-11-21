"""微信开放平台 HTTP 客户端基座（T0-07）。

封装 access_token 获取（平台第三方/component 模式预留）与通用 POST。
凭据来自 settings；商家侧小程序为授权模板实例，接口调用走商家 appid。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

WX_API_BASE = "https://api.weixin.qq.com"


class WeChatClient:
    """微信服务端 API 轻封装（httpx 异步）。"""

    def __init__(self, appid: str = "", secret: str = "") -> None:
        self.appid = appid or settings.WX_OPEN_APPID
        self.secret = secret or settings.WX_OPEN_SECRET
        self._client = httpx.AsyncClient(base_url=WX_API_BASE, timeout=10)

    async def close(self) -> None:
        await self._client.aclose()

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        resp = await self._client.get(path, params=params)
        resp.raise_for_status()
        data: Dict[str, Any] = resp.json()
        self._raise_on_error(data)
        return data

    async def post_json(self, path: str, payload: Dict[str, Any], params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        resp = await self._client.post(path, json=payload, params=params)
        resp.raise_for_status()
        data: Dict[str, Any] = resp.json()
        self._raise_on_error(data)
        return data

    @staticmethod
    def _raise_on_error(data: Dict[str, Any]) -> None:
        # 微信错误响应：{"errcode": 40001, "errmsg": "..."}
        errcode = data.get("errcode", 0)
        if errcode not in (0, None):
            raise RuntimeError(f"微信接口错误 errcode={errcode} errmsg={data.get('errmsg')}")
