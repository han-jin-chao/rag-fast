"""测试 meter_kb.multiagent.failure：三层错误处理的失败分类、重试、成本与决策。

覆盖：
  · 常量 MAX_RETRIES / DEFAULT_MAX_ITERATIONS / DEFAULT_COST_LIMIT；
  · classify_failure 的 8 类异常归一化（timeout/network/rate_limit/server_error/
    bad_request/auth/not_found/unknown）及可恢复标记；
  · FailureRecord.to_dict() 字段齐全；节点守卫对超长 message 截断到 300 字；
  · RetryPolicy 的重试上限、next_attempt 递增、attempts 计数与 reset(agent)/reset()；
  · CostTracker 的累加、超限判定、ratio/remaining（含 limit=0 不限制边界）；
  · node_guard 包裹异常/正常节点、元信息保留、无 retry_policy 时 attempt=1 兜底；
  · decide_failure_action 的 retry / skip / terminate 分支；
  · build_failure_summary 表格表头与 failure_to_llm_text 的节点名 + 类型。

failure 模块未落盘时整文件跳过（pytest.importorskip）。
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _ensure_langgraph() -> None:
    """failure.py 本身纯标准库，但导入子模块会先执行包 __init__（其导入 core 依赖
    langgraph）。测试环境未安装 langgraph 时注入最小替身，保证 failure 可导入。"""
    try:
        import langgraph  # noqa: F401

        return
    except ImportError:
        pass

    langgraph = types.ModuleType("langgraph")
    langgraph.__path__ = []

    graph = types.ModuleType("langgraph.graph")

    class _StateGraph:
        def __init__(self, *args, **kwargs):
            pass

        def add_node(self, *args, **kwargs):
            return self

        def add_edge(self, *args, **kwargs):
            return self

        def add_conditional_edges(self, *args, **kwargs):
            return self

        def compile(self):
            return None

    graph.StateGraph = _StateGraph
    graph.START = "__start__"
    graph.END = "__end__"

    message = types.ModuleType("langgraph.graph.message")
    message.add_messages = lambda left, right: list(left or []) + list(right or [])

    graph.message = message
    langgraph.graph = graph
    sys.modules["langgraph"] = langgraph
    sys.modules["langgraph.graph"] = graph
    sys.modules["langgraph.graph.message"] = message


_ensure_langgraph()
failure = pytest.importorskip("meter_kb.multiagent.failure")

from meter_kb.multiagent.failure import (  # noqa: E402
    DEFAULT_COST_LIMIT,
    DEFAULT_MAX_ITERATIONS,
    MAX_RETRIES,
    CostTracker,
    FailureRecord,
    RetryPolicy,
    build_failure_summary,
    classify_failure,
    decide_failure_action,
    failure_to_llm_text,
    node_guard,
)

_AT = "2026-01-01T00:00:00"


def _record(**overrides) -> FailureRecord:
    """构造一条默认合法的失败记录，便于各用例按需覆盖字段。"""
    data = dict(
        agent="research",
        error_type="timeout",
        message="boom",
        attempt=1,
        at=_AT,
        recoverable=True,
        action="retry",
    )
    data.update(overrides)
    return FailureRecord(**data)


# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
def test_constants():
    assert MAX_RETRIES == 2
    assert DEFAULT_MAX_ITERATIONS == 10
    assert DEFAULT_COST_LIMIT == 0.5


# --------------------------------------------------------------------------- #
# 失败分类
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "exc,expected",
    [
        (TimeoutError("timed out"), ("timeout", True)),
        (ConnectionError("connection reset"), ("network", True)),
        (Exception("429 rate limit"), ("rate_limit", True)),
        (Exception("500 server error"), ("server_error", True)),
        (Exception("400 bad request"), ("bad_request", False)),
        (Exception("401 unauthorized"), ("auth", False)),
        (Exception("404 not found"), ("not_found", False)),
        (ValueError("x"), ("unknown", True)),
    ],
)
def test_classify_failure(exc, expected):
    assert classify_failure(exc) == expected


# --------------------------------------------------------------------------- #
# FailureRecord
# --------------------------------------------------------------------------- #
def test_failure_record_to_dict_fields():
    d = _record().to_dict()
    assert set(d) == {
        "agent",
        "error_type",
        "message",
        "attempt",
        "at",
        "recoverable",
        "action",
    }
    assert d["agent"] == "research"
    assert d["error_type"] == "timeout"
    assert d["recoverable"] is True


def test_node_guard_truncates_long_message():
    """节点守卫捕获异常时把 message 截断到 300 字以内。"""

    @node_guard("research")
    async def boom(state):
        raise Exception("x" * 500)

    out = asyncio.run(boom({}))
    assert len(out["last_error"]["message"]) <= 300
    assert out["last_error"]["message"].startswith("x" * 10)


# --------------------------------------------------------------------------- #
# RetryPolicy
# --------------------------------------------------------------------------- #
def test_retry_policy_can_retry_and_next_attempt():
    rp = RetryPolicy(max_retries=2)
    assert rp.max_retries == 2
    assert rp.can_retry("research") is True  # 尚未尝试，可重试
    assert rp.next_attempt("research") == 1
    assert rp.attempts("research") == 1
    assert rp.can_retry("research") is True  # 已尝试 1 次，还剩 1 次重试
    assert rp.next_attempt("research") == 2
    assert rp.can_retry("research") is True  # 已尝试 2 次，刚好用满 2 次重试
    assert rp.next_attempt("research") == 3
    assert rp.can_retry("research") is False  # 首次 + 2 次重试已用尽 → 不再重试


def test_retry_policy_default_max_retries():
    assert RetryPolicy().max_retries == MAX_RETRIES


def test_retry_policy_reset():
    rp = RetryPolicy(max_retries=2)
    rp.next_attempt("research")
    rp.next_attempt("writer")
    rp.reset("research")
    assert rp.attempts("research") == 0
    assert rp.attempts("writer") == 1  # 未受影响
    rp.reset()
    assert rp.attempts("writer") == 0


# --------------------------------------------------------------------------- #
# CostTracker
# --------------------------------------------------------------------------- #
def test_cost_tracker_exceeded():
    ct = CostTracker(limit=0.5)
    assert ct.exceeded() is False
    ct.add(0.3)
    ct.add(0.3)
    assert ct.total == pytest.approx(0.6)
    assert ct.exceeded() is True
    assert ct.ratio() == pytest.approx(1.2)
    assert ct.remaining() <= 1e-9  # ≈0 或负数


def test_cost_tracker_unlimited():
    ct = CostTracker(limit=0)
    ct.add(100.0)
    assert ct.exceeded() is False
    assert ct.remaining() == float("inf")
    assert ct.ratio() == 0.0


# --------------------------------------------------------------------------- #
# node_guard
# --------------------------------------------------------------------------- #
def test_node_guard_catches_exception():
    @node_guard("research")
    async def boom(state):
        raise TimeoutError("timed out")

    out = asyncio.run(boom({}))
    assert out["next"] == "supervisor"
    assert len(out["errors"]) == 1
    assert out["last_error"]["error_type"] == "timeout"
    assert out["errors"][0]["agent"] == "research"


def test_node_guard_passthrough():
    @node_guard("writer")
    async def ok(state):
        return {"draft": "hi"}

    assert asyncio.run(ok({})) == {"draft": "hi"}


def test_node_guard_preserves_metadata():
    @node_guard("research")
    async def my_node(state):
        """我的文档"""
        return {}

    assert my_node.__name__ == "my_node"
    assert my_node.__doc__ == "我的文档"


def test_node_guard_attempt_without_retry_policy():
    @node_guard("research")
    async def boom(state):
        raise ConnectionError("connection reset")

    out = asyncio.run(boom({}))
    assert out["last_error"]["attempt"] == 1


def test_node_guard_uses_retry_policy_attempt():
    rp = RetryPolicy(max_retries=2)
    rp.next_attempt("research")  # 已尝试 1 次
    state = {"retry_policy": rp, "errors": []}

    @node_guard("research")
    async def boom(s):
        raise ValueError("x")

    out = asyncio.run(boom(state))
    assert out["last_error"]["attempt"] == 2
    assert len(state["errors"]) == 1


# --------------------------------------------------------------------------- #
# decide_failure_action
# --------------------------------------------------------------------------- #
def test_decide_failure_action_retry():
    res = decide_failure_action(
        _record(), RetryPolicy(2), iterations=1, max_iterations=10
    )
    assert res["action"] == "retry"
    assert res["next"] == "research"


def test_decide_failure_action_skip():
    rp = RetryPolicy(2)
    rp.next_attempt("research")
    rp.next_attempt("research")
    rp.next_attempt("research")  # 首次 + 2 次重试均已用尽
    res = decide_failure_action(
        _record(attempt=3), rp, iterations=1, max_iterations=10
    )
    assert res["action"] == "skip"
    assert res["next"] == "write"


def test_decide_failure_action_retry_twice_before_skip():
    """max_retries=2 对应「重试两次」：前两次失败 retry，第 3 次失败才 skip。"""
    rp = RetryPolicy(2)
    actions: list[str] = []
    for attempt in range(1, 4):
        rp.next_attempt("research")  # 与 node_guard 一致：每次失败登记一次尝试
        actions.append(
            decide_failure_action(
                _record(attempt=attempt), rp, iterations=1, max_iterations=10
            )["action"]
        )
    assert actions == ["retry", "retry", "skip"]


def test_decide_failure_action_terminate_unrecoverable():
    res = decide_failure_action(
        _record(recoverable=False, error_type="bad_request"),
        RetryPolicy(2),
        iterations=1,
        max_iterations=10,
    )
    assert res["action"] == "terminate"
    assert res["next"] == "finalize"


def test_decide_failure_action_terminate_iterations():
    res = decide_failure_action(
        _record(), RetryPolicy(2), iterations=10, max_iterations=10
    )
    assert res["action"] == "terminate"


def test_decide_failure_action_terminate_cost():
    ct = CostTracker(0.5)
    ct.add(0.6)
    res = decide_failure_action(
        _record(), RetryPolicy(2), iterations=1, max_iterations=10, cost_tracker=ct
    )
    assert res["action"] == "terminate"


# --------------------------------------------------------------------------- #
# 摘要 / 展示
# --------------------------------------------------------------------------- #
def test_build_failure_summary_header():
    text = build_failure_summary([_record().to_dict()])
    assert "|" in text
    assert "Agent" in text or "节点" in text


def test_failure_to_llm_text_contains_node_and_type():
    text = failure_to_llm_text([_record(agent="research", error_type="timeout").to_dict()])
    assert "research" in text
    assert "timeout" in text
