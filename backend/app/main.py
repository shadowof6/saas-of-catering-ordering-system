"""应用入口（T0-01）。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.core.config import settings
from app.core.exceptions import BizError
from app.core.tenant_context import set_tenant_context

# 参数校验错误的中文提示映射
_FIELD_NAMES = {
    "name": "商家名称",
    "contact_phone": "联系电话",
    "package_name": "套餐名称",
    "owner_username": "店长账号",
    "owner_password": "店长密码",
    "username": "用户名",
    "password": "密码",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：开发期自动建表（生产使用 alembic 迁移，DEBUG=False 时跳过）
    if settings.DEBUG:
        from app.db.base import Base
        from app.db.session import engine
        import app.models  # noqa: F401 注册模型
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield
    # 关闭：释放数据库与 Redis 连接
    from app.db.session import engine
    from app.core.redis import _client
    await engine.dispose()
    await _client.aclose()


app = FastAPI(title=settings.APP_NAME, version="0.1.0", lifespan=lifespan)

# CORS：商家 Web 后台本地联调
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def reset_tenant_context(request: Request, call_next):
    """每个请求开始前清空租户上下文（ContextVar 隔离，防串号）。"""
    set_tenant_context(None)
    return await call_next(request)


@app.exception_handler(BizError)
async def biz_error_handler(request: Request, exc: BizError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message, "data": None},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """参数校验失败：统一响应格式 + 可读中文提示（如「店长密码：至少 8 个字符」）。"""
    messages = []
    for err in exc.errors():
        field = ".".join(str(loc) for loc in err.get("loc", ()) if loc != "body")
        field = _FIELD_NAMES.get(field.split(".")[-1], field)
        msg = err.get("msg", "参数错误")
        if msg.startswith("String should have at least"):
            # pydantic v2: "String should have at least 8 characters"
            import re as _re
            m = _re.search(r"at least (\d+)", msg)
            msg = f"长度不能少于 {m.group(1)} 个字符" if m else "长度不足"
        elif err.get("type") == "missing" or msg == "Field required":
            msg = "不能为空"
        messages.append(f"{field or '参数'}{('：' + msg) if msg else ''}")
    return JSONResponse(
        status_code=422,
        content={"code": "VALIDATION_ERROR", "message": "；".join(messages), "data": None},
    )


app.include_router(api_router, prefix="/api/v1")

# 商品图片等静态资源对外访问
from fastapi.staticfiles import StaticFiles

Path(settings.STATIC_DIR).mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=settings.STATIC_DIR), name="static")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """站点图标（消除浏览器自动请求的 404）。"""
    from fastapi.responses import FileResponse

    return FileResponse(Path(settings.STATIC_DIR) / "favicon.ico", media_type="image/x-icon")


@app.middleware("http")
async def no_cache_html(request: Request, call_next):
    """HTML 页面禁止缓存：H5 发版后浏览器立即拿到新版（避免旧 index.html 引用失效资源）。"""
    response = await call_next(request)
    ctype = response.headers.get("content-type", "")
    if ctype.startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response

# Windows 下 mimetypes 从注册表读取 .js 类型可能错误地返回 text/plain，
# 导致浏览器拒绝执行 ES Module —— 显式声明正确的 MIME 类型
import mimetypes

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/png", ".png")

# H5 网页版（本地部署：浏览器直接访问，与后端同源免跨域）
# 自动扫描各商家的构建产物：/h5/{商家ID}/（构建目录 h5-{商家ID}）
_MINIAPPS = Path(__file__).resolve().parents[2] / "miniapps"
_h5_build = _MINIAPPS / "customer" / "dist" / "build"
if _h5_build.exists():
    # 先挂具体商家路径（/h5/{tid}/），再挂默认 /h5 —— Starlette 按注册顺序匹配
    for d in sorted(_h5_build.glob("h5-*")):
        if d.is_dir() and (d / "index.html").exists():
            tid = d.name.split("-", 1)[1]
            app.mount(f"/h5/{tid}", StaticFiles(directory=d, html=True), name=f"customer-h5-{tid}")
    if (_default := _h5_build / "h5").exists():
        app.mount("/h5/1", StaticFiles(directory=_default, html=True), name="customer-h5-1")
        app.mount("/h5", StaticFiles(directory=_default, html=True), name="customer-h5")
if (_vh5 := _MINIAPPS / "verify" / "dist" / "build" / "h5").exists():
    app.mount("/verify-h5", StaticFiles(directory=_vh5, html=True), name="verify-h5")
