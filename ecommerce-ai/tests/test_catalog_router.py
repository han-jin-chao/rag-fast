"""service.routers.catalog 商品 / 素材接口测试。

覆盖：商品查询（命中 / 未知型号 / 缺字段 422）、素材检索（关键词 / 空关键词 / 缺省字段）、
素材列表与销售对话列表。用 FastAPI TestClient 驱动路由，全程走内存数据，
不依赖 Milvus / LLM / 网络；catalog 路由本身不读取全局 state，故无需真实 AppState。
"""

from __future__ import annotations


def test_get_product_ok(catalog_client):
    resp = catalog_client.post("/api/catalog/product", json={"model": "DTZ1352"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "DTZ1352" in body["text"]
    assert "单价" in body["text"]


def test_get_product_case_insensitive(catalog_client):
    resp = catalog_client.post("/api/catalog/product", json={"model": "dtz1352"})
    assert resp.status_code == 200
    assert "DTZ1352" in resp.json()["text"]


def test_get_product_unknown_model(catalog_client):
    resp = catalog_client.post("/api/catalog/product", json={"model": "NOPE"})
    assert resp.status_code == 200
    assert "未找到" in resp.json()["text"]


def test_get_product_missing_field_returns_422(catalog_client):
    resp = catalog_client.post("/api/catalog/product", json={})
    assert resp.status_code == 422


def test_post_materials_keyword(catalog_client):
    resp = catalog_client.post("/api/catalog/materials", json={"keyword": "0.2S"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["count"] == 2
    assert all(isinstance(item, dict) for item in body["items"])


def test_post_materials_empty_keyword_lists_all(catalog_client):
    resp = catalog_client.post("/api/catalog/materials", json={"keyword": ""})
    assert resp.status_code == 200
    assert resp.json()["count"] == 3


def test_post_materials_missing_keyword_defaults_all(catalog_client):
    resp = catalog_client.post("/api/catalog/materials", json={})
    assert resp.status_code == 200
    assert resp.json()["count"] == 3


def test_get_materials_lists_all(catalog_client):
    resp = catalog_client.get("/api/catalog/materials")
    assert resp.status_code == 200
    assert resp.json()["count"] == 3


def test_get_sales_logs(catalog_client):
    resp = catalog_client.get("/api/catalog/sales-logs")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["count"] == 2
    assert {item["sid"] for item in body["items"]} == {"s-001", "s-002"}


def test_search_products_endpoint_applies_constraints(catalog_client):
    resp = catalog_client.post(
        "/api/catalog/search", json={"query": "三相电表", "price_max": 500}
    )
    assert resp.status_code == 200
    body = resp.json()
    # 硬约束优先：500 元预算内只有单相表，1280 元的三相表必须被过滤掉
    assert all(item["price"] <= 500 for item in body["items"])
    assert "DTZ1352" not in [item["model"] for item in body["items"]]


def test_search_products_endpoint_returns_spec_matched(catalog_client):
    resp = catalog_client.post(
        "/api/catalog/search", json={"specs": {"准确度": "0.5S"}, "limit": 3}
    )
    body = resp.json()
    assert body["count"] == 1
    assert body["items"][0]["model"] == "DTZY1352"


def test_search_products_endpoint_rejects_negative_price(catalog_client):
    resp = catalog_client.post("/api/catalog/search", json={"price_min": -1})
    assert resp.status_code == 422