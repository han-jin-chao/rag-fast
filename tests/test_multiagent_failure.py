"""测试 meter_kb.multiagent.core 的三层错误处理集成。

覆盖：
  · AgentState 新增字段（errors / retry_policy / cost_tracker / max_iterations /
    failure_summary / termination_reason）；
  · new_run_state 初始化：errors=[]、retry_policy/cost_tracker 类型、
    max_iterations、handled_errors=0、termination_reason=""；
  · _route_after_supervisor 的 retry / terminate 新分支与既有 research / write /
    review / revise / finalize 路由；
  · node_guard 与状态集成（异常节点 → errors 且 next=supervisor）；
  · supervisor_node 提示词包含失败摘要（monkeypatch make_supervisor 捕获 prompt）；
  · _emit 事件记录；
  · finalize_node 在 termination_reason 下输出「提前终止」，否则行为不变。

core.py 顶层 import langgraph，而测试环境未安装该依赖，故先注入最小替身保证可导入；
若 core / failure 仍未就绪则整文件跳过（pytest.importorskip）。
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


# --------------------------------------------------------------------------- #
# AgentState 新字段
# --------------------------------------------------------------------------- #
def test_agent_state_has_new_fields():
    annotations = core.AgentState.__annotations__
    for field in (
        "errors",
        "retry_policy",
        "cost_tracker",
        "max_iterations",
        "failure_summary",
        "termination_reason",
        "degraded",
    ):
        assert field in annotations


# --------------------------------------------------------------------------- #
# new_run_state 初始化
# --------------------------------------------------------------------------- #
def test_new_run_state_error_defaults():
    state = core.new_run_state("任务", "fast", "tid", None)
    assert state["errors"] == []
    assert state["handled_errors"] == 0
    assert state["termination_reason"] == ""
    assert state["failure_summary"] == ""
    assert state["degraded"] is False


def test_new_run_state_retry_cost_and_max_iterations():
    state = core.new_run_state("任务", "fast", "tid", None)
    assert isinstance(state["retry_policy"], failure.RetryPolicy)
    assert isinstance(state["cost_tracker"], failure.CostTracker)
    assert state["max_iterations"] == failure.DEFAULT_MAX_ITERATIONS


# --------------------------------------------------------------------------- #
# _route_after_supervisor
# --------------------------------------------------------------------------- #
def test_route_after_supervisor_retry():
    assert core._route_after_supervisor({"next": "retry", "target_agent": "research"}) == "research"


def test_route_after_supervisor_terminate():
    assert core._route_after_supervisor({"next": "terminate"}) == "finalize"


@pytest.mark.parametrize(
    "nxt,expected",
    [
        ("research", "research"),
        ("write", "write"),
        ("review", "review"),
        ("revise", "revise"),
        ("finalize", "finalize"),
    ],
)
def test_route_after_supervisor_existing(nxt, expected):
    state = {"next": nxt, "draft": "草稿", "iterations": 1}
    assert core._route_after_supervisor(state) == expected


# --------------------------------------------------------------------------- #
# 节点守卫集成
# --------------------------------------------------------------------------- #
def test_node_guard_integration_returns_errors_and_supervisor():
    @failure.node_guard("research")
    async def boom(state):
        raise TimeoutError("timed out")

    out = asyncio.run(boom({}))
    assert len(out["errors"]) == 1
    assert out["next"] == "supervisor"
    assert out["last_error"]["error_type"] == "timeout"


# --------------------------------------------------------------------------- #
# supervisor 提示词包含失败摘要
# --------------------------------------------------------------------------- #
def test_supervisor_prompt_contains_failure_summary(monkeypatch):
    captured = {}

    class FakeSupervisor:
        async def ainvoke(self, prompt):
            captured["prompt"] = prompt
            return core.SupervisorDecision(next="research", reason="继续取证")

    monkeypatch.setattr(core, "make_supervisor", lambda: FakeSupervisor())

    state = {
        "task": "测试任务",
        "messages": [],
        "iterations": 0,
        "max_iterations": 10,
        "handled_errors": 0,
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
        "retry_policy": None,
        "cost_tracker": None,
        "loop_guard": None,
    }
    asyncio.run(core.supervisor_node(state))
    assert "失败记录" in captured["prompt"]


# --------------------------------------------------------------------------- #
# _emit 事件记录
# --------------------------------------------------------------------------- #
def test_supervisor_skip_marks_degraded(monkeypatch):
    """skip 分支必须写 degraded=True，后续写作/定稿据此标注「信息有限」。"""

    class FakeSupervisor:
        async def ainvoke(self, prompt):
            return core.SupervisorDecision(next="research", reason="继续取证")

    monkeypatch.setattr(core, "make_supervisor", lambda: FakeSupervisor())
    monkeypatch.setattr(
        core,
        "decide_failure_action",
        lambda *a, **k: {
            "action": "skip",
            "reason": "超过最大重试次数（2），跳过该节点",
            "next": "write",
            "target_agent": "research",
        },
    )
    state = {
        "task": "测试任务",
        "messages": [],
        "iterations": 1,
        "max_iterations": 10,
        "handled_errors": 0,
        "errors": [
            {
                "agent": "research",
                "error_type": "timeout",
                "message": "timed out",
                "attempt": 3,
                "at": "2026-01-01T00:00:00",
                "recoverable": True,
                "action": "skip",
            }
        ],
        "retry_policy": None,
        "cost_tracker": None,
        "loop_guard": None,
        "degraded": False,
    }
    out = asyncio.run(core.supervisor_node(state))
    assert out["next"] == "write"
    assert out["degraded"] is True


# --------------------------------------------------------------------------- #
# _emit 事件记录
# --------------------------------------------------------------------------- #
def test_emit_records_event():
    sink: list = []
    core.set_event_sink(sink)
    try:
        core._emit({}, "dispatch", "supervisor", "hello", next="research")
        assert len(sink) == 1
        assert sink[0]["type"] == "dispatch"
        assert sink[0]["text"] == "hello"
        assert sink[0]["next"] == "research"
    finally:
        core.set_event_sink(None)


# --------------------------------------------------------------------------- #
# finalize_node
# --------------------------------------------------------------------------- #
def test_finalize_node_with_termination_reason():
    out = asyncio.run(
        core.finalize_node(
            {"draft": "草稿内容", "termination_reason": "达到最大迭代次数（10）"}
        )
    )
    assert "提前终止" in out["answer"]
    assert "草稿内容" in out["answer"]


def test_finalize_node_normal_unchanged():
    out = asyncio.run(core.finalize_node({"draft": "正常答案"}))
    assert out["answer"] == "正常答案"


def test_finalize_node_marks_limited_info_when_degraded():
    out = asyncio.run(core.finalize_node({"draft": "## 结论\n结论内容", "degraded": True}))
    assert "信息有限" in out["answer"]
    assert "结论内容" in out["answer"]
    assert out["answer"].startswith(">")


def test_finalize_node_degraded_no_duplicate_marker():
    out = asyncio.run(
        core.finalize_node({"draft": "> ⚠️ 信息有限：已有标注\n正文", "degraded": True})
    )
    assert out["answer"].count("信息有限") == 1
