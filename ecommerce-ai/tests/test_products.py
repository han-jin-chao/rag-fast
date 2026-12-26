"""ecom_kb.products 纯内存数据层测试。

覆盖：商品查询（大小写、缺失、空输入）、素材模糊检索（空关键词、命中、大小写、
无结果）、销售对话列表结构。全部为内存数据，不依赖任何外部服务。
"""

from __future__ import annotations

import pytest

from ecom_kb.products import (
    MATERIALS,
    PRODUCTS,
    SALES_LOGS,
    list_sales_logs,
    query_product,
    search_material,
    search_products,
)


# ---------------------------- query_product ---------------------------- #
def test_query_product_existing_upper():
    p = query_product("DTZ1352")
    assert p is not None
    assert p["model"] == "DTZ1352"
    assert p["category"] == "三相智能电能表"
    assert p["price"] == 1280.0
    assert "准确度" in p["specs"]


def test_query_product_case_insensitive():
    assert query_product("dtz1352")["model"] == "DTZ1352"
    assert query_product("Dtz1352")["model"] == "DTZ1352"


def test_query_product_missing_returns_none():
    assert query_product("NOT-EXIST") is None


def test_query_product_empty_string_returns_none():
    assert query_product("") is None


def test_query_product_all_known_models():
    for model in PRODUCTS:
        assert query_product(model)["model"] == model


# ---------------------------- search_material ---------------------------- #
def test_search_material_empty_keyword_returns_all():
    items = search_material("")
    assert len(items) == len(MATERIALS) == 3
    assert {m["mid"] for m in items} == set(MATERIALS)


def test_search_material_none_keyword_returns_all():
    # None 视作空关键词，返回全部
    assert len(search_material(None)) == len(MATERIALS)


def test_search_material_keyword_hit():
    items = search_material("0.2S")
    assert items
    assert all("0.2S" in (m["content"] + m["title"]) for m in items)
    assert {m["mid"] for m in items} == {"m-datasheet-dtz1352", "m-copy-dtz1352"}


def test_search_material_match_by_model():
    items = search_material("dtz1352")
    assert {m["mid"] for m in items} == {"m-datasheet-dtz1352", "m-copy-dtz1352"}


def test_search_material_no_match():
    assert search_material("不存在的关键词XYZ") == []


def test_search_material_result_is_dict_copy():
    items = search_material("规格书")
    assert items and isinstance(items[0], dict)
    assert {"mid", "model", "kind", "title", "content"} <= set(items[0])


# ---------------------------- list_sales_logs ---------------------------- #
def test_list_sales_logs_count_and_structure():
    logs = list_sales_logs()
    assert len(logs) == len(SALES_LOGS) == 2
    for log in logs:
        assert {"sid", "customer", "sales", "turns"} <= set(log)
        assert isinstance(log["turns"], list) and log["turns"]
        assert all("role" in t and "content" in t for t in log["turns"])


def test_list_sales_logs_contains_expected_ids():
    assert {log["sid"] for log in list_sales_logs()} == {"s-001", "s-002"}


# ---------------------------- search_products ---------------------------- #
def test_search_products_no_filter_returns_all_sorted_by_price():
    items = search_products()
    assert len(items) == len(PRODUCTS) == 3
    prices = [item["price"] for item in items]
    assert prices == sorted(prices)


def test_search_products_price_range_is_hard_filter():
    items = search_products(price_max=500)
    assert [item["model"] for item in items] == ["DDZY1352"]


def test_search_products_min_stock():
    assert [item["model"] for item in search_products(min_stock=1000)] == ["DDZY1352"]


def test_search_products_category_contains():
    items = search_products(category="单相")
    assert [item["model"] for item in items] == ["DDZY1352"]


def test_search_products_spec_filter():
    """参数过滤只看结果是否都满足，不假设库里参数值不被其他用例改过。"""
    items = search_products(specs={"准确度": "0.5S"})
    assert "DTZY1352" in [item["model"] for item in items]
    assert all("0.5s" in item["specs"]["准确度"].lower() for item in items)


def test_search_products_spec_filter_multi_token():
    """参数值支持多词全部命中（空格/逗号分隔）。"""
    items = search_products(specs={"通信": "4G 645"})
    assert [item["model"] for item in items] == ["DTZ1352"]


def test_search_products_certs_all_required():
    items = search_products(certs=["国网"])
    assert [item["model"] for item in items] == ["DTZ1352"]


def test_search_products_query_exact_model_ranks_first():
    items = search_products("DTZ1352")
    assert items[0]["model"] == "DTZ1352"
    assert items[0]["score"] >= 10
    assert any("型号精确命中" in r for r in items[0]["match_reasons"])


def test_search_products_query_with_constraints():
    """关键词是软条件、预算才是硬约束：500 元内不会返回 1280 元的三相表。"""
    items = search_products("三相 电表", price_max=500)
    assert all(item["price"] <= 500 for item in items)
    assert "DTZ1352" not in [item["model"] for item in items]


def test_search_products_limit_zero():
    assert search_products(limit=0) == []


def test_search_products_limit_truncates():
    assert len(search_products(limit=2)) == 2


# ---------------------------- dataclass to_dict ---------------------------- #
def test_product_to_dict_roundtrip():
    from ecom_kb.products import Product

    p = Product(model="X", category="c", specs={"k": "v"}, price=1.0, stock=2,
                lead_time="1d", certs=["A"])
    d = p.to_dict()
    assert d == {"model": "X", "category": "c", "specs": {"k": "v"},
                 "price": 1.0, "stock": 2, "lead_time": "1d", "certs": ["A"]}


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))