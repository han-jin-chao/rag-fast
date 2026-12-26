"""商品 / 素材路由：直接查领域数据（不走 LLM）。"""

from __future__ import annotations

from fastapi import APIRouter

from ecom_kb.products import (
    db_status,
    list_sales_logs,
    query_product,
    reload,
    search_material,
    search_products,
)
from ecom_kb.tools import query_product_tool
from ..schemas import MaterialQuery, ProductQuery, ProductSearchQuery

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.post("/product")
def get_product(req: ProductQuery) -> dict:
    """按型号查商品：保留 text（兼容旧前端），并附加结构化 product 字段。"""
    return {
        "ok": True,
        "text": query_product_tool(req.model),
        "product": query_product(req.model),
    }


@router.post("/materials")
def get_materials(req: MaterialQuery) -> dict:
    items = search_material(req.keyword or "")
    return {"ok": True, "count": len(items), "items": items}
@router.post("/search")
def search_catalog(req: ProductSearchQuery) -> dict:
    """结构化商品检索：价格 / 库存 / 资质 / 参数先过滤，关键词只影响排序。"""
    items = search_products(
        req.query,
        category=req.category,
        price_min=req.price_min,
        price_max=req.price_max,
        min_stock=req.min_stock,
        certs=req.certs,
        specs=req.specs,
        limit=req.limit,
    )
    return {"ok": True, "count": len(items), "items": items}


@router.get("/materials")
def list_materials() -> dict:
    items = search_material("")
    return {"ok": True, "count": len(items), "items": items}


@router.get("/sales-logs")
def sales_logs() -> dict:
    return {"ok": True, "count": len(list_sales_logs()), "items": list_sales_logs()}


@router.post("/reload")
def reload_catalog() -> dict:
    """从 SQLite（data/products.db）重新载入领域数据到内存缓存。"""
    return reload()


@router.get("/status")
def catalog_status() -> dict:
    """返回领域数据落库状态（DB 路径 / 状态 / 各表条数）。"""
    return {"ok": True, **db_status()}
