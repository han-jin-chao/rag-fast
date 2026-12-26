"""ecom_kb.memory.store 归档存储 + ecom_kb.tools 纯函数工具测试（全离线）。

覆盖：
  · MemoryStore：路径清洗、追加 / 列出 / 清空、空文件、compact_if_needed 截断与跳过；
  · tools：五个纯函数工具的命中 / 未命中 / 空数据分支、build_local_tools 构造、
    LOCAL_FALLBACK 与工具同名同语义。

不触碰真实 data/memory（用 tmp_path），不依赖 LangChain 真实实现。
"""

from __future__ import annotations

import json

import pytest

from ecom_kb.memory.store import MemoryStore
from ecom_kb.tools import (
    LOCAL_FALLBACK,
    build_local_tools,
    get_sales_log_tool,
    list_sales_logs_tool,
    query_product_tool,
    search_material_tool,
    sync_product_spec,
)


# ---------------------------- MemoryStore ---------------------------- #
def test_archive_path_sanitizes_thread_id(tmp_path):
    store = MemoryStore(str(tmp_path))
    path = store._archive_path("thread/1:abc 中文")
    assert path.parent == tmp_path
    assert path.name.startswith("archive-")
    assert "/" not in path.name and ":" not in path.name


def test_archive_append_list_clear(tmp_path):
    store = MemoryStore(str(tmp_path))
    assert store.list_archive("t1") == []
    store.archive_append("t1", "human", "你好")
    store.archive_append("t1", "ai", "您好")
    rows = store.list_archive("t1")
    assert [r["role"] for r in rows] == ["human", "ai"]
    assert rows[0]["content"] == "你好"
    store.clear_archive("t1")
    assert store.list_archive("t1") == []


def test_clear_archive_missing_is_noop(tmp_path):
    MemoryStore(str(tmp_path)).clear_archive("never-existed")


def test_list_archive_skips_blank_lines(tmp_path):
    store = MemoryStore(str(tmp_path))
    path = store._archive_path("t2")
    path.write_text(json.dumps({"role": "human", "content": "a"}) + "\n\n\n", encoding="utf-8")
    assert len(store.list_archive("t2")) == 1


def test_compact_if_needed_truncates_old_rows(tmp_path, monkeypatch):
    import ecom_kb.memory.store as store_mod

    monkeypatch.setattr(store_mod, "COMPACT_EVERY", 2)   # max_rows = 4
    monkeypatch.setattr(store_mod, "KEEP_RECENT", 1)     # keep_rows = 2
    store = MemoryStore(str(tmp_path))
    for i in range(6):
        store.archive_append("t3", "human" if i % 2 == 0 else "ai", f"m{i}")
    store.compact_if_needed(None, {}, "t3")
    rows = store.list_archive("t3")
    assert len(rows) == 2
    assert rows[-1]["content"] == "m5"


def test_compact_if_needed_skips_when_short(tmp_path, monkeypatch):
    import ecom_kb.memory.store as store_mod

    monkeypatch.setattr(store_mod, "COMPACT_EVERY", 10)
    store = MemoryStore(str(tmp_path))
    store.archive_append("t4", "human", "a")
    store.compact_if_needed(None, {}, "t4")
    assert len(store.list_archive("t4")) == 1


def test_finalize_is_noop(tmp_path):
    assert MemoryStore(str(tmp_path)).finalize(None, {}, "t5") is None


# ---------------------------- tools 纯函数 ---------------------------- #
def test_query_product_tool_hit_and_miss():
    text = query_product_tool("DTZ1352")
    assert "DTZ1352" in text and "单价" in text and "库存" in text
    assert "未找到型号" in query_product_tool("NO-SUCH-MODEL")


def test_search_material_tool_hit_and_miss():
    assert "DTZ1352" in search_material_tool("0.2S")
    assert "暂无" in search_material_tool("不存在的素材关键词")


def test_list_sales_logs_tool():
    text = list_sales_logs_tool()
    assert "客户" in text and "轮" in text


def test_get_sales_log_tool_hit_and_miss():
    text = get_sales_log_tool("s-001")
    assert "s-001" in text and "销售" in text
    assert "未找到会话" in get_sales_log_tool("s-999")


def test_sync_product_spec_hit_and_miss():
    assert "已同步" in sync_product_spec("DTZ1352", "准确度", "0.5S级")
    assert "无法同步" in sync_product_spec("NO-SUCH-MODEL", "准确度", "x")


def test_build_local_tools_names():
    names = {t.name for t in build_local_tools()}
    assert names == {"query_product", "search_material", "list_sales_logs",
                     "get_sales_log", "sync_product_spec", "export_sales_logs"}


def test_local_fallback_same_semantics():
    assert set(LOCAL_FALLBACK) == {"query_product", "search_material", "list_sales_logs",
                                   "get_sales_log", "sync_product_spec", "export_sales_logs"}
    assert "DTZ1352" in LOCAL_FALLBACK["query_product"]({"model": "DTZ1352"})
    assert "s-001" in LOCAL_FALLBACK["get_sales_log"]({"sid": "s-001"})
    assert "暂无" in LOCAL_FALLBACK["search_material"]({"keyword": "无此素材"})
    assert LOCAL_FALLBACK["list_sales_logs"]({}) == list_sales_logs_tool()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))