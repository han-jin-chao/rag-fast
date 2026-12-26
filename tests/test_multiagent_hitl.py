"""人在回路（HITL）回归：LangGraph interrupt() 真挂起-恢复的图内逻辑。

覆盖：
  1. `approval_node` 用 `interrupt()` 挂起，恢复值归一为 proceed / revise / terminate；
     无有效输入时 fail-closed（terminate），不交付未验证结论；
  2. `_route_after_supervisor` 在「死循环 / 降级 / 提前终止」时转 approval，
     未开启或不可用时保持原定稿行为（向后兼容）；
  3. `_route_after_approval` 的路由分支；
  4. `build_graph` 注册 approval 节点与出边；
  5. `new_run_state` 的 HITL 默认字段。

本机未安装 langgraph，故先注入最小替身保证 core.py 可导入；
`_human_interrupt` / `_hitl_available` 由测试替换，不依赖真实 LangGraph。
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

        def compile(self, **kwargs):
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
runtime_mod = pytest.importorskip("meter_kb.resource_serde")


class _RecordingGraph:
    """记录节点与条件边，用于断言 approval 节点已接线。"""

    def __init__(self, *args, **kwargs):
        self.nodes: list[str] = []
        self.conditional: list[tuple] = []

    def add_node(self, name, fn):
        self.nodes.append(name)
        return self

    def add_edge(self, *args, **kwargs):
        return self

    def add_conditional_edges(self, source, path, mapping=None):
        self.conditional.append((source, mapping))
        return self

    def compile(self, **kwargs):
        return {"nodes": self.nodes, "conditional": self.conditional}


def _hitl_state(**extra) -> dict:
    state = core.new_run_state("排查一下这只表为什么计量偏快", "fast", "t-hitl", object())
    state.update({"draft": "结论：计量偏快可能由接线错误导致。", "degraded": True})
    state.update(extra)
    return state


# --------------------------------------------------------------------------- #
# 1. 决策归一
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "raw,action",
    [
        ({"action": "proceed"}, "proceed"),
        ({"action": "REVISE", "note": "再查"}, "revise"),
        ("terminate", "terminate"),
        ({"action": "unknown"}, "terminate"),
        (None, "terminate"),
        ("", "terminate"),
    ],
)
def test_normalize_hitl_decision(raw, action) -> None:
    assert core._normalize_hitl_decision(raw)["action"] == action


def test_normalize_hitl_decision_keeps_note() -> None:
    out = core._normalize_hitl_decision({"action": "revise", "note": "补 0.5S 级证据"})
    assert out == {"action": "revise", "note": "补 0.5S 级证据"}


def test_normalize_hitl_decision_none_is_fail_closed() -> None:
    """无有效输入 = 未确认：必须终止，不能默认放行。"""
    out = core._normalize_hitl_decision(None)
    assert out["action"] == "terminate"
    assert "未收到有效人工决策" in out["note"]


# --------------------------------------------------------------------------- #
# 2. 挂起载荷
# --------------------------------------------------------------------------- #
def test_build_hitl_payload_reasons_and_options() -> None:
    payload = core._build_hitl_payload(_hitl_state())
    assert "证据不完整" in payload["summary"]
    assert payload["round"] == 1
    assert payload["evidenceCount"] == 0
    assert [o["action"] for o in payload["options"]] == ["proceed", "revise", "terminate"]
    assert payload["threadId"] == "t-hitl"


def test_build_hitl_payload_includes_loop_signal_kind() -> None:
    payload = core._build_hitl_payload(
        _hitl_state(loop_signal={"kind": "same_tool", "detail": "重复调用"})
    )
    assert "死循环防护触发" in payload["summary"]
    assert "same_tool" in payload["summary"]


# --------------------------------------------------------------------------- #
# 3. approval 节点：三种决策 + fail-closed
# --------------------------------------------------------------------------- #
def test_approval_node_proceed(monkeypatch) -> None:
    monkeypatch.setattr(core, "_human_interrupt", lambda payload: {"action": "proceed"})
    out = asyncio.run(core.approval_node(_hitl_state()))
    assert out["next"] == "finalize"
    assert out["hitl_rounds"] == 1
    assert out["hitl_history"][0]["action"] == "proceed"
    assert out["hitl_decision"]["action"] == "proceed"


def test_approval_node_revise_uses_note_as_critique(monkeypatch) -> None:
    monkeypatch.setattr(
        core, "_human_interrupt", lambda payload: {"action": "revise", "note": "补 0.5S 级证据"}
    )
    out = asyncio.run(core.approval_node(_hitl_state()))
    assert out["next"] == "revise"
    assert out["critique"] == "补 0.5S 级证据"


def test_approval_node_revise_falls_back_to_existing_critique(monkeypatch) -> None:
    monkeypatch.setattr(core, "_human_interrupt", lambda payload: {"action": "revise"})
    out = asyncio.run(core.approval_node(_hitl_state(critique="评分 0.4｜需返工")))
    assert out["critique"] == "评分 0.4｜需返工"


def test_approval_node_terminate(monkeypatch) -> None:
    monkeypatch.setattr(core, "_human_interrupt", lambda payload: {"action": "terminate"})
    out = asyncio.run(core.approval_node(_hitl_state()))
    assert out["next"] == "finalize"
    assert out["termination_reason"] == "人工终止"


def test_approval_node_invalid_input_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(core, "_human_interrupt", lambda payload: None)
    out = asyncio.run(core.approval_node(_hitl_state()))
    assert out["next"] == "finalize"
    assert out["termination_reason"] == "人工终止"


def test_approval_node_appends_history_across_rounds(monkeypatch) -> None:
    monkeypatch.setattr(core, "_human_interrupt", lambda payload: {"action": "revise"})
    state = _hitl_state(
        hitl_rounds=1,
        hitl_history=[{"round": 1, "action": "proceed", "note": "", "at": "x"}],
    )
    out = asyncio.run(core.approval_node(state))
    assert out["hitl_rounds"] == 2
    assert len(out["hitl_history"]) == 2


# --------------------------------------------------------------------------- #
# 4. 路由
# --------------------------------------------------------------------------- #
def test_route_after_supervisor_loop_signal_to_approval(monkeypatch) -> None:
    monkeypatch.setattr(core, "_needs_hitl", lambda s: True)
    out = core._route_after_supervisor({"loop_signal": {"kind": "same_tool"}, "draft": "d"})
    assert out == "approval"


def test_route_after_supervisor_loop_signal_finalize_when_hitl_unavailable() -> None:
    """本机未装 langgraph：_hitl_available() 为 False，保持原定稿行为。"""
    out = core._route_after_supervisor({"loop_signal": {"kind": "x"}, "draft": "d"})
    assert out == "finalize"


def test_route_after_supervisor_degraded_finalize_to_approval(monkeypatch) -> None:
    monkeypatch.setattr(core, "_needs_hitl", lambda s: bool(s.get("degraded")))
    out = core._route_after_supervisor({"next": "finalize", "draft": "d", "degraded": True})
    assert out == "approval"


def test_route_after_supervisor_clean_finalize_stays_finalize(monkeypatch) -> None:
    monkeypatch.setattr(core, "_needs_hitl", lambda s: False)
    out = core._route_after_supervisor({"next": "finalize", "draft": "d"})
    assert out == "finalize"


def test_route_after_approval_branches() -> None:
    assert core._route_after_approval({"next": "revise", "draft": "d"}) == "revise"
    assert core._route_after_approval({"next": "revise"}) == "write"
    assert core._route_after_approval({"next": "finalize"}) == "finalize"
    assert core._route_after_approval({}) == "finalize"


# --------------------------------------------------------------------------- #
# 5. _needs_hitl 的边界
# --------------------------------------------------------------------------- #
def test_needs_hitl_requires_trigger(monkeypatch) -> None:
    monkeypatch.setattr(core, "_hitl_available", lambda: True)
    assert core._needs_hitl(_hitl_state()) is True
    clean = core.new_run_state("普通问题", "fast", "t", object())
    assert core._needs_hitl(clean) is False


def test_needs_hitl_respects_max_rounds(monkeypatch) -> None:
    monkeypatch.setattr(core, "_hitl_available", lambda: True)
    state = _hitl_state(hitl_rounds=core.HITL["max_rounds"])
    assert core._needs_hitl(state) is False


def test_needs_hitl_disabled_flag(monkeypatch) -> None:
    monkeypatch.setattr(core, "_hitl_available", lambda: True)
    assert core._needs_hitl(_hitl_state(hitl_enabled=False)) is False


def test_needs_hitl_requires_content(monkeypatch) -> None:
    """没有草稿也没有部分结果时不得挂起（否则 finalize 输出空答案）。"""
    monkeypatch.setattr(core, "_hitl_available", lambda: True)
    state = _hitl_state(draft="", degraded=True)
    assert core._needs_hitl(state) is False


# --------------------------------------------------------------------------- #
# 6. 图接线与初始状态
# --------------------------------------------------------------------------- #
def test_build_graph_registers_approval_node(monkeypatch) -> None:
    monkeypatch.setattr(core, "StateGraph", _RecordingGraph)
    out = core.build_graph(object())
    assert "approval" in out["nodes"]
    mapping = dict(out["conditional"])
    assert "approval" in mapping["supervisor"]
    assert set(mapping["approval"]) == {"write", "revise", "finalize"}


def test_new_run_state_hitl_defaults() -> None:
    state = core.new_run_state("任务", "fast", "tid", None)
    assert state["hitl_enabled"] is True
    assert state["hitl_rounds"] == 0
    assert state["hitl_payload"] is None
    assert state["hitl_decision"] is None
    assert state["hitl_history"] == []


# --------------------------------------------------------------------------- #
# 7. 运行时资源：不可序列化，落盘剥离、恢复注入
# --------------------------------------------------------------------------- #
def test_build_runtime_resources_includes_all_keys() -> None:
    res = core.build_runtime_resources("任务", "FAULT_DIAGNOSIS", "IDX", worker="W")
    assert set(res) == {
        "_index", "loop_guard", "retry_policy", "cost_tracker", "research_worker",
    }
    assert res["_index"] == "IDX"
    assert res["research_worker"] == "W"


def test_res_prefers_state_then_runtime() -> None:
    token = core.set_runtime({"loop_guard": "FROM_RUNTIME"})
    try:
        assert core._res({}, "loop_guard") == "FROM_RUNTIME"
        assert core._res({"loop_guard": "FROM_STATE"}, "loop_guard") == "FROM_STATE"
    finally:
        core.set_runtime(None)
    assert core._res({}, "loop_guard") is None


class LoopGuard:
    """名字与真实 LoopGuard 一致，触发按类型名剥离。"""


class _StrictInner:
    """模拟 msgpack：遇到资源对象就抛 TypeError。"""

    def __init__(self):
        self.calls: list = []

    def dumps_typed(self, obj):
        self.calls.append(obj)
        if _has_resource(obj):
            raise TypeError("Type is not msgpack serializable")
        return ("json", b"ok")

    def loads_typed(self, data):
        return data


def _has_resource(obj) -> bool:
    if isinstance(obj, dict):
        return any(_has_resource(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(_has_resource(v) for v in obj)
    return type(obj).__name__ in runtime_mod.RESOURCE_TYPE_NAMES


def test_resource_safe_serde_strips_resources_but_keeps_versions() -> None:
    """channel_versions 也用了同名键，误剥会让版本号变 None 导致恢复失败。"""
    inner = _StrictInner()
    serde = runtime_mod.ResourceSafeSerde(inner)
    checkpoint = {
        "channel_values": {"_index": LoopGuard(), "loop_guard": LoopGuard(), "draft": "x"},
        "channel_versions": {"_index": "1", "loop_guard": "2", "draft": "3"},
    }
    serde.dumps_typed(checkpoint)
    assert len(inner.calls) == 2  # 第一次失败，剥离后重试
    stripped = inner.calls[1]
    assert stripped["channel_values"]["_index"] is None
    assert stripped["channel_values"]["loop_guard"] is None
    assert stripped["channel_values"]["draft"] == "x"
    assert stripped["channel_versions"] == {"_index": "1", "loop_guard": "2", "draft": "3"}


def test_resource_safe_serde_strips_bare_resource_object() -> None:
    inner = _StrictInner()
    serde = runtime_mod.ResourceSafeSerde(inner)
    serde.dumps_typed(LoopGuard())
    assert inner.calls[-1] is None


def test_resource_safe_serde_passes_through_serializable() -> None:
    inner = _StrictInner()
    serde = runtime_mod.ResourceSafeSerde(inner)
    serde.dumps_typed({"draft": "正常内容", "iterations": 2})
    assert len(inner.calls) == 1  # 不触发重试
