"""商品管理（T2-02）：CRUD、上下架、批量导入导出（CSV）、操作留痕。"""
from __future__ import annotations

import csv
import io
import json
from typing import List

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.shop import Category, Product
from app.schemas.shop import ProductCreateRequest, ProductOut, ProductUpdateRequest
from app.services.operation_log import record_operation
from app.services.renumber_service import renumber_by_sort

router = APIRouter(dependencies=[Depends(owner_only)])


async def _check_category(db: AsyncSession, tenant_id: int, category_id: int) -> None:
    exists = (
        await db.execute(
            select(Category.id).where(Category.id == category_id, Category.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if exists is None:
        raise BizError(code="CATEGORY_NOT_FOUND", message="分类不存在")


@router.get("")
async def list_products(
    category_id: int = 0,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    query = select(Product).where(Product.tenant_id == ctx.tenant_id)
    if category_id:
        query = query.where(Product.category_id == category_id)
    products = (await db.execute(query.order_by(Product.sort, Product.id))).scalars().all()
    return ok(data=[ProductOut.model_validate(p).model_dump() for p in products])


@router.post("")
async def create_product(
    body: ProductCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _check_category(db, ctx.tenant_id, body.category_id)
    product = Product(tenant_id=ctx.tenant_id, seq=None, **body.model_dump())
    db.add(product)
    await db.flush()
    await renumber_by_sort(db, Product, ctx.tenant_id)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="product.create", target_type="product", target_id=product.id,
        detail={"name": product.name, "price": product.price},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data=ProductOut.model_validate(product).model_dump(), message="创建成功")


@router.patch("/{product_id}")
async def update_product(
    product_id: int,
    body: ProductUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    product = (
        await db.execute(
            select(Product).where(Product.id == product_id, Product.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if product is None:
        raise BizError(code="PRODUCT_NOT_FOUND", message="商品不存在", http_status=404)
    if body.category_id is not None:
        await _check_category(db, ctx.tenant_id, body.category_id)

    changes = {}
    for field, value in body.model_dump(exclude_unset=True).items():
        old = getattr(product, field)
        if value != old:
            changes[field] = {"from": old, "to": value}
            setattr(product, field, value)
    await db.commit()

    if changes:
        await record_operation(
            db, ctx=ctx, action="product.update", target_type="product", target_id=product.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    # 新增/排序变化后重排编号（删除/导入同理）
    if "sort" in changes or "category_id" in changes:
        await renumber_by_sort(db, Product, ctx.tenant_id)
        await db.commit()
    return ok(data=ProductOut.model_validate(product).model_dump())


@router.post("/import")
async def import_products(
    file: UploadFile,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """批量导入（CSV，UTF-8）。

    表头：name,category_id,price,stock,sort,is_on_sale
    价格单位：元（自动转分）。逐行校验，错误行汇总返回，正确行入库。
    """
    raw = await file.read()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        rows: List[dict] = list(reader)
    except UnicodeDecodeError:
        raise BizError(code="FILE_ENCODE_ERROR", message="文件需为 UTF-8 编码的 CSV")

    # 本店分类白名单（防跨租户 category_id 注入）
    valid_category_ids = set(
        (
            await db.execute(select(Category.id).where(Category.tenant_id == ctx.tenant_id))
        ).scalars().all()
    )

    created, errors = [], []
    for no, row in enumerate(rows, start=2):
        try:
            name = (row.get("name") or "").strip()
            category_id = int(row.get("category_id") or 0)
            price_yuan = float(row.get("price") or 0)
            if not name or category_id not in valid_category_ids:
                raise ValueError("名称为空或分类不存在")
            product = Product(
                tenant_id=ctx.tenant_id,
                seq=await next_seq(db, Product, ctx.tenant_id),
                name=name,
                category_id=category_id,
                price=int(round(price_yuan * 100)),
                stock=int(row.get("stock") or -1),
                sort=int(row.get("sort") or 0),
                is_on_sale=(row.get("is_on_sale", "true").strip().lower() != "false"),
            )
            db.add(product)
            created.append(name)
        except (ValueError, TypeError) as e:
            errors.append({"line": no, "reason": str(e) or "格式错误"})
    await db.commit()
    # 导入后按排序规则重排编号
    await renumber_by_sort(db, Product, ctx.tenant_id)
    await db.commit()

    await record_operation(
        db, ctx=ctx, action="product.import", target_type="product",
        detail={"created": len(created), "failed": len(errors)},
        client_ip=request.client.host if request.client else "",
    )
    return ok(data={"created": len(created), "errors": errors})


@router.get("/export")
async def export_products(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    products = (
        await db.execute(
            select(Product).where(Product.tenant_id == ctx.tenant_id).order_by(Product.category_id, Product.sort)
        )
    ).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["name", "category_id", "price", "stock", "sort", "is_on_sale"])
    for p in products:
        writer.writerow([p.name, p.category_id, f"{p.price / 100:.2f}", p.stock, p.sort, "true" if p.is_on_sale else "false"])
    buf.seek(0)
    return StreamingResponse(
        iter(["﻿" + buf.getvalue()]),  # BOM：Excel 打开不乱码
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=products.csv"},
    )
