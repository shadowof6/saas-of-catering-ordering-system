"""商品分类管理（T2-01）：商家店长专用，操作留痕。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner_only
from app.core.constants import Status
from app.core.exceptions import BizError, ok
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.models.shop import Category, Product
from app.schemas.shop import CategoryCreateRequest, CategoryUpdateRequest
from app.services.operation_log import record_operation
from app.services.renumber_service import renumber_by_sort

router = APIRouter(dependencies=[Depends(owner_only)])


@router.get("")
async def list_categories(
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cats = (
        await db.execute(
            select(Category).where(Category.tenant_id == ctx.tenant_id).order_by(Category.seq, Category.id)
        )
    ).scalars().all()
    return ok(data=[
        {"id": c.id, "seq": c.seq, "name": c.name, "sort": c.sort, "status": c.status,
         "gift_coupon_template_id": c.gift_coupon_template_id, "gift_coupon_count": c.gift_coupon_count}
        for c in cats
    ])


@router.post("")
async def create_category(
    body: CategoryCreateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cat = Category(tenant_id=ctx.tenant_id, seq=None, name=body.name, sort=body.sort,
                   status=Status.ENABLED.value,
                   gift_coupon_template_id=body.gift_coupon_template_id,
                   gift_coupon_count=body.gift_coupon_count)
    db.add(cat)
    await db.flush()
    # 编号动态跟随排序（新增/删除/排序调整后自动刷新为 1..N）
    await renumber_by_sort(db, Category, ctx.tenant_id)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="category.create", target_type="category", target_id=cat.id,
        detail={"name": cat.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(data={"id": cat.id, "seq": cat.seq, "name": cat.name}, message="创建成功")


@router.patch("/{category_id}")
async def update_category(
    category_id: int,
    body: CategoryUpdateRequest,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cat = (
        await db.execute(
            select(Category).where(Category.id == category_id, Category.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if cat is None:
        raise BizError(code="CATEGORY_NOT_FOUND", message="分类不存在", http_status=404)

    changes = {}
    if body.name is not None and body.name != cat.name:
        changes["name"] = {"from": cat.name, "to": body.name}
        cat.name = body.name
    if body.sort is not None and body.sort != cat.sort:
        changes["sort"] = {"from": cat.sort, "to": body.sort}
        cat.sort = body.sort
    if body.status is not None and body.status != cat.status:
        changes["status"] = {"from": cat.status, "to": body.status}
        cat.status = body.status
    for field in ("gift_coupon_template_id", "gift_coupon_count"):
        value = getattr(body, field)
        if value is not None and value != getattr(cat, field):
            changes[field] = {"from": getattr(cat, field), "to": value}
            setattr(cat, field, value)
    await db.commit()
    # 排序变化后重排编号
    if "sort" in changes:
        await renumber_by_sort(db, Category, ctx.tenant_id)
        await db.commit()

    if changes:
        await record_operation(
            db, ctx=ctx, action="category.update", target_type="category", target_id=cat.id,
            detail=changes, client_ip=request.client.host if request.client else "",
        )
    return ok(message="已保存")


@router.delete("/{category_id}")
async def delete_category(
    category_id: int,
    request: Request,
    ctx: TenantContext = Depends(owner_only),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除分类：分类下存在商品时禁止删除（参照券类型/分组的防误删口径）。"""
    cat = (
        await db.execute(
            select(Category).where(Category.id == category_id, Category.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if cat is None:
        raise BizError(code="CATEGORY_NOT_FOUND", message="分类不存在", http_status=404)

    product_count = len(
        (
            await db.execute(
                select(Product.id).where(Product.category_id == cat.id, Product.tenant_id == ctx.tenant_id)
            )
        ).all()
    )
    if product_count > 0:
        raise BizError(code="CATEGORY_IN_USE", message=f"该分类下有 {product_count} 个商品，请先移出后再删除")

    await db.delete(cat)
    await db.commit()
    await renumber_by_sort(db, Category, ctx.tenant_id)
    await db.commit()
    await record_operation(
        db, ctx=ctx, action="category.delete", target_type="category", target_id=category_id,
        detail={"name": cat.name}, client_ip=request.client.host if request.client else "",
    )
    return ok(message="已删除")
