"""ecom_kb.usage token 用量采集测试（进程内内存存储，全离线）。

覆盖：record 写入与字段兜底、summary 聚合（按模型 / 会话、排序）、since 时间窗口、
recent 倒序与 limit、reset 清空、环形缓冲上限截断。
"""

from __future__ import annotations

import pytest

from ecom_kb import usage as usage_store


@pytest.fixture(autouse=True)
def _clean():
    """每个用例前后清空进程内记录，避免用例间串味。"""
    usage_store.reset()
    yield
    usage_store.reset()


def test_record_defaults_and_overrides():
    row = usage_store.record("m1", 10, 20)
    assert row["model"] == "m1"
    assert row["promptTokens"] == 10 and row["completionTokens"] == 20
    assert row["session"] == "default" and row["scene"] == "chat"
    assert row["ts"] > 0

    row2 = usage_store.record(None, None, None, session="s1", scene="eval")
    assert row2["model"] == "unknown"
    assert row2["promptTokens"] == 0 and row2["completionTokens"] == 0
    assert row2["session"] == "s1" and row2["scene"] == "eval"


def test_summary_aggregates_by_model_and_session():
    usage_store.record("m1", 10, 5, session="s1")
    usage_store.record("m1", 1, 2, session="s1")
    usage_store.record("m2", 100, 50, session="s2")
    data = usage_store.summary()
    assert data["service"] == "ecommerce-ai"
    assert data["recordCount"] == 3
    assert data["inputTokens"] == 111
    assert data["outputTokens"] == 57
    assert data["totalTokens"] == 168
    # 按 totalTokens 倒序：m2(150) 在 m1(18) 之前
    assert [m["name"] for m in data["byModel"]] == ["m2", "m1"]
    assert data["byModel"][1]["calls"] == 2
    assert [s["name"] for s in data["bySession"]] == ["s2", "s1"]


def test_since_filters_by_timestamp():
    import time

    t0 = time.time()
    usage_store.record("m1", 10, 10)
    time.sleep(0.01)
    usage_store.record("m2", 1, 1)
    window = usage_store.since(t0 + 0.005)
    assert window["recordCount"] == 1
    assert window["byModel"][0]["name"] == "m2"


def test_recent_order_and_limit():
    for i in range(5):
        usage_store.record("m", i, 0)
    recent = usage_store.recent(3)
    assert len(recent) == 3
    assert [r["promptTokens"] for r in recent] == [4, 3, 2]  # 倒序


def test_reset_returns_cleared_count():
    usage_store.record("m", 1, 1)
    usage_store.record("m", 1, 1)
    assert usage_store.reset() == 2
    assert usage_store.summary()["recordCount"] == 0


def test_ring_buffer_truncates_old_records(monkeypatch):
    monkeypatch.setattr(usage_store, "_MAX_RECORDS", 3)
    for i in range(5):
        usage_store.record("m", i, 0)
    rows = usage_store.recent(10)
    assert len(rows) == 3
    assert {r["promptTokens"] for r in rows} == {2, 3, 4}


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))