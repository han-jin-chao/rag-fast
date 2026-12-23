"""商品 / 素材路由：直接查领域数据（不走 LLM）。"""

from __future__ import annotations

from fastapi import APIRouter

from ecom_kb.products import list_sales_logs, search_material
from ecom_kb.tools import query_product_tool
from ..schemas import MaterialQuery, ProductQuery

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.post("/product")
def get_product(req: ProductQuery) -> dict:
    return {"ok": True, "text": query_product_tool(req.model)}


@router.post("/materials")
def get_materials(req: MaterialQuery) -> dict:
    items = search_material(req.keyword or "")
    return {"ok": True, "count": len(items), "items": items}


@router.get("/materials")
def list_materials() -> dict:
    items = search_material("")
    return {"ok": True, "count": len(items), "items": items}


@router.get("/sales-logs")
def sales_logs() -> dict:
    return {"ok": True, "count": len(list_sales_logs()), "items": list_sales_logs()}
