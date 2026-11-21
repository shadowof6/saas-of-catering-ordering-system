"""全局配置（T0-05 基础设施配置中心）。

所有配置通过环境变量 / .env 注入，默认值仅供本地开发使用。
"""
from __future__ import annotations

from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ===== 应用 =====
    APP_NAME: str = "saas-catering"
    DEBUG: bool = True
    # JWT 签发方
    TOKEN_ISSUER: str = "saas-catering"
    # token 有效期（秒）：店长/服务员 12 小时
    TOKEN_EXPIRE_SECONDS: int = 12 * 3600

    # ===== 数据库（T0-02 多租户：共享数据库 + tenant_id 隔离） =====
    # 生产使用 MySQL；本地冒烟可用 sqlite+aiosqlite:///./dev.db
    DATABASE_URL: str = "mysql+aiomysql://root:root@localhost:3306/saas_catering?charset=utf8mb4"
    DB_ECHO: bool = False

    # ===== Redis（T0-05：签到 / Token / 动态券码 / 核销会话 / 开关状态缓存） =====
    REDIS_URL: str = "redis://localhost:6379/0"

    # ===== 安全（T0-04 / T8-01） =====
    # JWT 签名密钥，生产必须通过环境变量注入强随机值
    SECRET_KEY: str = "dev-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    # 短信验证码限流：同手机号 60 秒内仅可发送 1 次（阶段三启用）
    SMS_CODE_INTERVAL_SECONDS: int = 60
    # 动态券码有效期（秒），阶段四启用
    DYNAMIC_COUPON_CODE_TTL: int = 60

    # ===== 静态资源（商品图片） =====
    STATIC_DIR: str = "static"

    # ===== H5 网页版挂载目录（本地部署：构建产物由后端直接服务） =====
    CUSTOMER_H5_DIR: str = "../miniapps/customer/dist/build/h5"
    VERIFY_H5_DIR: str = "../miniapps/verify/dist/build/h5"

    # ===== 坐席二维码 =====
    # 二维码指向的落地页前缀（顾客扫码后小程序解析 c 参数换取坐席信息）
    SEAT_QR_URL_BASE: str = "https://h5.example.com/scan"

    # ===== 微信三方（T0-07） =====
    # 平台第三方平台 appid/secret（服务商模式，小程序模板授权用）
    WX_OPEN_APPID: str = ""
    WX_OPEN_SECRET: str = ""
    # 微信支付：平台商户号 / API v3 密钥 / 证书序列号 / 私钥路径
    # 商家独立商户号参数按租户存库（阶段二支付功能落地时扩展）
    WXPAY_MCH_ID: str = ""
    WXPAY_API_V3_KEY: str = ""
    WXPAY_CERT_SERIAL_NO: str = ""
    WXPAY_PRIVATE_KEY_PATH: str = ""
    WXPAY_NOTIFY_URL_BASE: str = "https://api.example.com/api/v1/wxpay/notify"

    # ===== CORS（商家 Web 后台开发联调） =====
    CORS_ORIGINS: List[str] = ["http://localhost:5173"]

    # ===== 首个平台管理员（seed 脚本使用） =====
    PLATFORM_ADMIN_USERNAME: str = "admin"
    PLATFORM_ADMIN_PASSWORD: str = "admin123456"


settings = Settings()
