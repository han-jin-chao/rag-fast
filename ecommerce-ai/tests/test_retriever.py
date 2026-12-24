"""ecom_kb.retriever 检索器测试。

覆盖：按模式构建检索器时的 top_k、fast 模式不触发 rerank 且按 retrieve_top_k 截断、
deep 模式调用 rerank 并传入 rerank_top_k、未知模式抛 KeyError。
通过 FakeIndex / monkeypatch rerank_documents 完全隔离 Milvus 与网络。
"""

from __future__ import annotations

import pytest

import ecom_kb.retriever as retriever


class _TextNode:
    def __init__(self, text: str):
        self.text = text


class _NodeWrapper:
    def __init__(self, text: str):
        self.node = _TextNode(text)


class _FakeRetriever:
    def __init__(self, nodes):
        self._nodes = nodes

    def retrieve(self, query: str):
        return list(self._nodes)


class _FakeIndex:
    def __init__(self, nodes):
        self._nodes = nodes
        self.last_top_k = None

    def as_retriever(self, similarity_top_k: int):
        self.last_top_k = similarity_top_k
        return _FakeRetriever(self._nodes)


def _nodes(n: int):
    return [_NodeWrapper(f"片段{i}") for i in range(n)]


def test_build_retriever_fast_top_k():
    index = _FakeIndex(_nodes(3))
    retriever.build_retriever(index, "fast")
    assert index.last_top_k == 5


def test_build_retriever_deep_top_k():
    index = _FakeIndex(_nodes(3))
    retriever.build_retriever(index, "deep")
    assert index.last_top_k == 40


def test_retrieve_fast_truncates_and_skips_rerank(monkeypatch):
    def _boom(*args, **kwargs):  # fast 模式不应调用 rerank
        raise AssertionError("fast 模式不应触发 rerank")

    monkeypatch.setattr(retriever, "rerank_documents", _boom)
    index = _FakeIndex(_nodes(10))
    result = retriever.retrieve(index, "问题", mode="fast")
    assert len(result) == 5


def test_retrieve_deep_calls_rerank(monkeypatch):
    calls = {}

    def _fake_rerank(query, nodes, top_n):
        calls["query"] = query
        calls["top_n"] = top_n
        calls["count"] = len(nodes)
        return nodes[:2]

    monkeypatch.setattr(retriever, "rerank_documents", _fake_rerank)
    index = _FakeIndex(_nodes(10))
    result = retriever.retrieve(index, "问题", mode="deep")
    assert calls == {"query": "问题", "top_n": 15, "count": 10}
    assert len(result) == 2


def test_retrieve_unknown_mode_raises():
    with pytest.raises(KeyError):
        retriever.retrieve(_FakeIndex(_nodes(1)), "q", mode="turbo")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))