"""微信支付 V3 封装（T0-07）。

资金边界（需求红线）：所有支付走【商家独立商户号】，资金直达商家账户，
平台零资金触碰。商家 mch_id / 商户私钥 / APIv3 密钥按租户存库后注入本服务
（阶段二支付功能落地时扩展 MerchantUser/StoreConfig 关联字段与证书管理）。

已实现骨架：
- JSAPI 下单（balance 不足微信补付场景）
- 支付回调验签占位（平台侧证书管理就绪后启用）
- 退款（订单退款场景）
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

WXPAY_API_BASE = "https://api.mch.weixin.qq.com"


class WeChatPayService:
    """微信支付 API v3 异步客户端（单商家商户号实例）。"""

    def __init__(
        self,
        *,
        mch_id: str,
        appid: str,
        private_key_path: str = "",
        cert_serial_no: str = "",
        api_v3_key: str = "",
    ) -> None:
        self.mch_id = mch_id
        self.appid = appid
        self.api_v3_key = api_v3_key or settings.WXPAY_API_V3_KEY
        self.cert_serial_no = cert_serial_no or settings.WXPAY_CERT_SERIAL_NO
        self._private_key_path = private_key_path or settings.WXPAY_PRIVATE_KEY_PATH
        self._client = httpx.AsyncClient(base_url=WXPAY_API_BASE, timeout=10)

    async def close(self) -> None:
        await self._client.aclose()

    # ---------- 下单 ----------

    async def jsapi_order(
        self,
        *,
        out_trade_no: str,
        total_fee: int,
        description: str,
        payer_openid: str,
        notify_url: str = "",
        attach: str = "",
    ) -> Dict[str, Any]:
        """JSAPI 下单，返回前端 wx.requestPayment 所需参数（paySign 由调用方生成或此处扩展）。

        total_fee 单位：分。out_trade_no 商户订单号（租户前缀防撞：{tenant_id}-{订单号}）。
        """
        payload = {
            "appid": self.appid,
            "mchid": self.mch_id,
            "description": description,
            "out_trade_no": out_trade_no,
            "attach": attach,
            "notify_url": notify_url or settings.WXPAY_NOTIFY_URL_BASE,
            "amount": {"total": total_fee, "currency": "CNY"},
            "payer": {"openid": payer_openid},
        }
        return await self._post_with_auth("/v3/pay/transactions/jsapi", payload)

    async def query_order(self, out_trade_no: str) -> Dict[str, Any]:
        return await self._get_with_auth(
            f"/v3/pay/transactions/out-trade-no/{out_trade_no}",
            params={"mchid": self.mch_id},
        )

    # ---------- 退款 ----------

    async def refund(
        self,
        *,
        out_trade_no: str,
        out_refund_no: str,
        refund_fee: int,
        total_fee: int,
        reason: str = "",
        notify_url: str = "",
    ) -> Dict[str, Any]:
        payload = {
            "out_trade_no": out_trade_no,
            "out_refund_no": out_refund_no,
            "reason": reason,
            "notify_url": notify_url or settings.WXPAY_NOTIFY_URL_BASE + "/refund",
            "amount": {"refund": refund_fee, "total": total_fee, "currency": "CNY"},
        }
        return await self._post_with_auth("/v3/refund/domestic/refunds", payload)

    # ---------- 回调 ----------

    def verify_notify(self, headers: Dict[str, str], body: bytes) -> Optional[Dict[str, Any]]:
        """回调验签 + AES-GMC 解密。

        TODO(阶段二)：加载平台证书完成 Wechatpay-Signature 验签，
        用 api_v3_key 做 AES-256-GCM 解密 resource.ciphertext。
        未完成前不得放行任何回调业务处理。
        """
        raise NotImplementedError("支付回调验签未启用前，禁止处理任何支付通知")

    # ---------- 内部 ----------

    async def _post_with_auth(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        authorization = self._build_authorization("POST", path, body)
        resp = await self._client.post(
            path, content=body, headers={
                "Content-Type": "application/json",
                "Authorization": authorization,
                "User-Agent": "saas-catering/1.0",
            }
        )
        resp.raise_for_status()
        result: Dict[str, Any] = resp.json()
        return result

    async def _get_with_auth(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        authorization = self._build_authorization("GET", path, "")
        resp = await self._client.get(
            path, params=params, headers={"Authorization": authorization, "User-Agent": "saas-catering/1.0"}
        )
        resp.raise_for_status()
        result: Dict[str, Any] = resp.json()
        return result

    def _build_authorization(self, method: str, path: str, body: str) -> str:
        """构造 Authorization: WECHATPAY2-SHA256-RSA2048 签名。

        TODO(阶段二)：加载商户私钥对 `{method}\\n{path}\\n{timestamp}\\n{nonce}\\n{body}\\n`
        做 RSA-SHA256 签名。当前为骨架，密钥未配置时显式报错而非静默降级。
        """
        if not self._private_key_path:
            raise RuntimeError("微信支付商户私钥未配置，无法发起支付请求")
        nonce = uuid.uuid4().hex
        # 签名串拼接与签名实现待商户证书管理模块就绪后补齐
        raise NotImplementedError("RSA 签名待商户证书管理模块实现")
