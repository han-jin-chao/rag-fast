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