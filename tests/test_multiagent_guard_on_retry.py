"""失败重试/跳过/终止分支不得绕过循环守卫（P1）。

回归点：`supervisor_node` 中循环守卫的 `observe` 必须在失败处置块
（retry / skip / terminate 三条 return）之前执行，否则反复失败→重试可无限
绕开 max_steps / max_same_tool 限制。

· `_observe_guard` 换成 spy：记录调用次数，返回 None 表示不中止；
· `make_supervisor` 换成返回固定 decision 的假 LLM；
· 用最小假对象补齐 cost_tracker / loop_guard；
· 断言失败处置轮次也各计一次 observe，且 should_abort=True 时 finalize 优先。
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _ensure_langgraph() -> None:
    """测试环境未安装 langgraph 时注入最小替身，使 core.py 顶层 import 成功。"""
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
core = pytest.importorskip("meter_kb.multiagent.core")
failure = pytest.importorskip("meter_kb.multiagent.failure")
loop_guard = pytest.importorskip("meter_kb.loop_guard")


class _FakeSupervisor:
    """返回固定 decision 的假 LLM（不真正调用外部模型）。"""

    async def ainvoke(self, prompt):
        return core.SupervisorDecision(next="research", reason="继续取证")


class _FakeTracker:
    """CostTracker 最小替身：不超限，不参与失败决策。"""

    limit = 0.0

    def exceeded(self):
        return False

    def add(self, amount):
        return 0.0


class _FakeGuard:
    """LoopGuard 最小替身：should_abort 与真实实现一致（critical 即中止）。"""

    def should_abort(self, sig):
        return (getattr(sig, "severity", "warn") or "").lower() == "critical"


def _make_state() -> dict:
    """一条可恢复的失败记录 + 首轮迭代，触发 retry 分支。"""
    return {
        "task": "x",
        "messages": [],
        "iterations": 1,
        "max_iterations": 10,
        "errors": [
            {
                "agent": "research",
                "error_type": "timeout",
                "message": "timed out",
                "attempt": 1,
                "at": "2026-01-01T00:00:00",
                "recoverable": True,
                "action": "retry",
            }
        ],
        "loop_guard": _FakeGuard(),
        "handled_errors": 0,
        "cost_tracker": _FakeTracker(),
        "retry_policy": failure.RetryPolicy(),
    }


def _abort_signal():
    """should_abort=True 的假信号（critical），模拟 critical 命中。"""
    return loop_guard.LoopSignal(
        kind="repeat_tool", detail="重复调用", step=1, severity="critical"
    )


def test_observe_guard_runs_on_retry_branch(monkeypatch):
    """retry 分支返回前必须已调用一次 observe（否则可无限重试绕过守卫）。"""
    monkeypatch.setattr(core, "make_supervisor", lambda: _FakeSupervisor())
    calls: list = []

    def fake_observe(guard, step, tool=None, args=None, output_text="", ctx_chars=0, error=None):
        calls.append(step)
        return None  # 不中止

    monkeypatch.setattr(core, "_observe_guard", fake_observe)

    state = _make_state()
    out = asyncio.run(core.supervisor_node(state))

    assert len(calls) >= 1, "失败处置轮次也必须调用 _observe_guard"
    assert out["next"] == "research"  # retry 目标（research 节点）


def test_guard_abort_takes_priority_over_retry(monkeypatch):
    """should_abort=True 时 finalize 必须优先于 retry。"""
    monkeypatch.setattr(core, "make_supervisor", lambda: _FakeSupervisor())
    # 避免测试写真实告警落盘
    monkeypatch.setattr(core, "alert", lambda *a, **k: None)

    def fake_observe(guard, step, tool=None, args=None, output_text="", ctx_chars=0, error=None):
        return _abort_signal()

    monkeypatch.setattr(core, "_observe_guard", fake_observe)

    state = _make_state()
    out = asyncio.run(core.supervisor_node(state))

    assert out["next"] == "finalize"
    assert "loop_signal" in out
