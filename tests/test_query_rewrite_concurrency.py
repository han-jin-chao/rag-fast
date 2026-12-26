"""测试 meter_kb.query_rewrite.retrieve_multi 的多路并发与异常隔离。

覆盖（P1 修复：串行逐路检索 + 异常静默降级）：
  · 并发：4 路 query 必须真正并发执行（观测最大并发数 >= 2），
    且返回的 variants / per_path 顺序与输入 query 顺序一致；
  · 异常：单路抛 RuntimeError 时记 logger.warning 且含路径名，
    该路按空结果处理，其余路仍返回结果。

并发判定用「并发计数器」而不是固定 sleep 比较耗时，避免时序抖动导致误判。
"""

from __future__ import annotations

import logging
import threading
import time

import pytest

qr = pytest.importorskip("meter_kb.query_rewrite")

from meter_kb.query_rewrite import retrieve_multi  # noqa: E402

QUESTION = "电表误差怎么计算"
PATHS = ["normalize", "expand", "decompose", "hyde"]
QUERIES = [
    "电表误差怎么计算 智能电能表 计量",
    "电表误差怎么计算 计量检定 误差分析",
    "电表误差怎么计算",
    "电表误差怎么计算 的答案通常包括：计量检定 定义 参数",
]


class FakeRetriever:
    """假 retriever：记录并发数，可指定某一路抛异常。"""

    def __init__(self, delay: float = 0.05, fail_query: str | None = None):
        self.delay = delay
        self.fail_query = fail_query
        self._lock = threading.Lock()
        self._active = 0
        self.max_active = 0
        self.calls: list[str] = []

    def retrieve(self, question: str) -> list[dict]:
        with self._lock:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
            self.calls.append(question)
        try:
            time.sleep(self.delay)
            if self.fail_query is not None and self.fail_query in question:
                raise RuntimeError(f"fake retrieve failed: {question}")
            return [{"fileName": f"{question}.pdf", "score": 1.0}]
        finally:
            with self._lock:
                self._active -= 1


def _patch_variants(monkeypatch):
    """固定 rewrite 产物，保证 4 路 query 与顺序可控。"""
    variants = [{"path": p, "query": q} for p, q in zip(PATHS, QUERIES)]

    def fake_rewrite(question, paths=None):
        return {
            "original": question,
            "variants": [dict(v) for v in variants],
            "changed": True,
            "reason": "",
        }

    monkeypatch.setattr(qr, "rewrite", fake_rewrite)


def test_retrieve_multi_runs_paths_concurrently(monkeypatch):
    _patch_variants(monkeypatch)
    fake = FakeRetriever(delay=0.05)
    monkeypatch.setattr(
        qr, "_retrieve_one", lambda index, question, k: fake.retrieve(question)
    )

    res = retrieve_multi(None, QUESTION, k=3, top_n=10)

    # 4 路各 sleep 0.05s，串行时最大并发数恒为 1
    assert fake.max_active >= 2, f"疑似串行检索，最大并发数={fake.max_active}"
    assert len(fake.calls) == len(QUERIES)

    # 返回顺序与输入 query 顺序一致
    assert [v["query"] for v in res["variants"]] == QUERIES
    assert len(res["per_path"]) == len(PATHS)
    for path, query in zip(PATHS, QUERIES):
        docs = res["per_path"][path]
        assert docs, f"路径 {path} 未返回结果"
        assert all(d["query"] == query for d in docs)


def test_retrieve_multi_isolates_failing_path(monkeypatch, caplog):
    _patch_variants(monkeypatch)
    fake = FakeRetriever(delay=0.0, fail_query=QUERIES[1])
    monkeypatch.setattr(
        qr, "_retrieve_one", lambda index, question, k: fake.retrieve(question)
    )

    with caplog.at_level(logging.WARNING, logger="meter_kb.query_rewrite"):
        res = retrieve_multi(None, QUESTION, k=3, top_n=10)

    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "检索路径" in r.getMessage()
    ]
    assert warnings, "单路检索失败必须记 logger.warning，不能静默降级"
    message = warnings[0].getMessage()
    assert PATHS[1] in message, f"warning 未包含路径名：{message}"
    assert "RuntimeError" in message or "fake retrieve failed" in message

    # 失败那一路按空结果处理，不影响其他路
    assert res["per_path"][PATHS[1]] == []
    for path in PATHS[:1] + PATHS[2:]:
        assert res["per_path"][path], f"路径 {path} 的结果被失败路拖垮"
    assert len(res["variants"]) == len(QUERIES)
    assert [v["query"] for v in res["variants"]] == QUERIES
