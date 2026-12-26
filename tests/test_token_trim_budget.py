"""测试 trim_nodes 的 token 预算边界（budget<=0 曾仍保留首节点并追加 64 token）。

根因：trim.py 首条节点超限时走 `trim_text(text, max(budget - used, 64))`，
budget<=0 时兜底为 64，违反预算，仍返回 1 个节点。

覆盖：
  · budget == 0 必须返回空节点列表；
  · budget < 0 同样返回空；
  · 正常预算下按 token 估算裁剪，保留尽可能多且不超预算；
  · 预算充足时全部保留且顺序不变。

count_tokens 被替换为按字符数计数的确定性实现，避免依赖 tiktoken 是否安装。
"""

from __future__ import annotations

import sys
import types

import pytest


def _ensure_langchain_core() -> None:
    """token_meter 包 __init__ 会导入 record（依赖 langchain_core），测试环境未安装，注入最小替身。

    与 tests/test_token_store_idempotent_consume.py 的处理方式一致。
    """
    try:
        import langchain_core.callbacks  # noqa: F401

        return
    except ImportError:
        pass

    langchain_core = types.ModuleType("langchain_core")
    langchain_core.__path__ = []
    callbacks = types.ModuleType("langchain_core.callbacks")
    callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})
    langchain_core.callbacks = callbacks
    sys.modules["langchain_core"] = langchain_core
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_core()

from meter_kb.token_meter import trim  # noqa: E402


def _node(text: str) -> types.SimpleNamespace:
    """构造带 .text 的检索节点（与 NodeWithScore 的最小结构一致）。"""
    return types.SimpleNamespace(text=text)


@pytest.fixture(autouse=True)
def _deterministic_tokens(monkeypatch):
    """把 count_tokens 换成 len(text)，使 token 数可精确断言。"""
    monkeypatch.setattr(trim, "count_tokens", lambda text: len(text))


def test_budget_zero_returns_empty():
    """用例 1：budget=0 → 不保留任何节点。"""
    nodes = [_node("a" * 60), _node("b" * 60)]
    result = trim.trim_nodes(nodes, budget=0)
    assert result["nodes"] == []
    assert result["kept"] == 0
    assert result["tokens"] == 0


def test_negative_budget_returns_empty():
    """用例 2：budget=-10 → 同样为空。"""
    result = trim.trim_nodes([_node("a" * 60)], budget=-10)
    assert result["nodes"] == []
    assert result["kept"] == 0


def test_budget_keeps_only_what_fits():
    """用例 3：budget=100，两个各 60 token 节点 → 只保留 1 个。"""
    n1, n2 = _node("a" * 60), _node("b" * 60)
    result = trim.trim_nodes([n1, n2], budget=100)
    assert result["nodes"] == [n1]
    assert result["kept"] == 1
    assert result["dropped"] == 1
    assert result["tokens"] <= 100


def test_sufficient_budget_keeps_all_in_order():
    """用例 4：预算充足 → 全部保留，顺序不变。"""
    nodes = [_node("a" * 30), _node("b" * 40), _node("c" * 50)]
    result = trim.trim_nodes(nodes, budget=1000)
    assert result["nodes"] == nodes
    assert [n.text for n in result["nodes"]] == ["a" * 30, "b" * 40, "c" * 50]
    assert result["tokens"] == 120


def test_first_node_is_truncated_to_budget():
    """用例 5：首条节点超过预算时必须截断，不得再兜底 64 token。"""
    result = trim.trim_nodes([_node("a" * 60)], budget=50)
    assert result["tokens"] <= 50, result
    assert result["kept"] <= 1


def test_tiny_budget_never_exceeds_one_token():
    """用例 6：budget=1 时同样不能突破预算。"""
    result = trim.trim_nodes([_node("a" * 60)], budget=1)
    assert result["tokens"] <= 1, result
