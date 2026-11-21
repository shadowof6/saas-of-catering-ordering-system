"""小程序模板授权服务（T0-07）。

方案 B（商家独立小程序模板授权模式）流程：
1. 商家将自有小程序授权给平台第三方平台（扫码授权，回调得到 authorization_code）；
2. 平台用 component_access_token 换取商家 authorizer_access_token / refresh_token；
3. 平台将统一模板代码上传至商家小程序并提交审核、发布（setdw / submit_audit）。

本模块为基座实现：token 交换与模板发布骨架；access_token 缓存于 Redis。
商家自行认证、自行年审（需求 §1.2），平台不代管资质。
"""
from __future__ import annotations

from typing import Any, Dict

from app.core.redis import get_redis
from app.services.wechat.client import WeChatClient

_AUTHORIZER_TOKEN_KEY = "wx:authorizer_token:{appid}"
_TOKEN_TTL_SECONDS = 6000  # 官方 7200，提前 20 分钟刷新


class MiniProgramTemplateService:
    """商家小程序模板授权管理。"""

    def __init__(self, client: WeChatClient) -> None:
        self.client = client

    # ---------- 授权 ----------

    async def exchange_authorization(self, authorization_code: str) -> Dict[str, Any]:
        """用授权码换取商家小程序授权 token（/cgi-bin/component/api_query_auth）。

        返回包含 authorizer_access_token / authorizer_refresh_token，
        后者需加密落库（tenant.wx_appid 关联，阶段一扩展持久化字段）。
        """
        return await self.client.post_json(
            "/cgi-bin/component/api_query_auth",
            payload={
                "component_appid": self.client.appid,
                "authorization_code": authorization_code,
            },
        )

    async def get_authorizer_token(self, authorizer_appid: str, refresh_token: str) -> str:
        """获取商家小程序 authorizer_access_token（Redis 缓存优先）。"""
        redis = get_redis()
        key = _AUTHORIZER_TOKEN_KEY.format(appid=authorizer_appid)
        cached = await redis.get(key)
        if cached:
            return cached
        data = await self.client.post_json(
            "/cgi-bin/component/api_authorizer_token",
            payload={
                "component_appid": self.client.appid,
                "authorizer_appid": authorizer_appid,
                "authorizer_refresh_token": refresh_token,
            },
        )
        token = data["authorizer_access_token"]
        await redis.setex(key, _TOKEN_TTL_SECONDS, token)
        return token

    # ---------- 模板发布 ----------

    async def upload_template_code(self, authorizer_appid: str, template_id: str, version: str, desc: str) -> Dict[str, Any]:
        """将平台模板代码上传到商家小程序（/wxa/devtools/commit）。"""
        token = await self._token_for(authorizer_appid)
        return await self.client.post_json(
            "/wxa/devtools/commit",
            payload={"template_id": template_id, "user_version": version, "user_desc": desc},
            params={"access_token": token},
        )

    async def submit_audit(self, authorizer_appid: str) -> Dict[str, Any]:
        """提交商家小程序审核（/wxa/submit_audit）。"""
        token = await self._token_for(authorizer_appid)
        return await self.client.post_json(
            "/wxa/submit_audit", payload={}, params={"access_token": token}
        )

    async def release(self, authorizer_appid: str) -> Dict[str, Any]:
        """发布已过审小程序（/wxa/release）。"""
        token = await self._token_for(authorizer_appid)
        return await self.client.post_json(
            "/wxa/release", payload={}, params={"access_token": token}
        )

    async def _token_for(self, authorizer_appid: str) -> str:
        # refresh_token 阶段一持久化后接入；此处从 Redis 回退取
        refresh = await get_redis().get(f"wx:authorizer_refresh:{authorizer_appid}") or ""
        return await self.get_authorizer_token(authorizer_appid, refresh)
