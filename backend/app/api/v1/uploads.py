"""商品图片上传（需求 §4.1.1：商品新增含图片）。"""
from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from app.api.deps import owner_only
from app.core.config import settings
from app.core.exceptions import BizError, ok

router = APIRouter(dependencies=[Depends(owner_only)])

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_SIZE = 5 * 1024 * 1024  # 5MB

# 静态目录：backend/static/products（启动时自动创建，由 /static 挂载对外提供）
PRODUCT_IMAGE_DIR = Path(settings.STATIC_DIR) / "products"


@router.post("/products/{product_id}/image")
async def upload_product_image(
    product_id: int,
    file: UploadFile,
    ctx=Depends(owner_only),
) -> dict:
    """上传商品图片：保存到本地静态目录，返回访问 URL（写入商品记录由前端随后调用商品更新接口完成）。"""
    PRODUCT_IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise BizError(code="FILE_TYPE_INVALID", message=f"仅支持图片格式：{'/'.join(ALLOWED_EXT)}")
    content = await file.read()
    if len(content) > MAX_SIZE:
        raise BizError(code="FILE_TOO_LARGE", message="图片不能超过 5MB")

    filename = f"p{product_id}_{secrets.token_hex(6)}{ext}"
    path = PRODUCT_IMAGE_DIR / filename
    path.write_bytes(content)

    url = f"/static/products/{filename}"
    return ok(data={"url": url}, message="上传成功")
