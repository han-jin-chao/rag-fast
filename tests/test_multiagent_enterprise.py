"""多 Agent 工作流的企业级改造回归：checkpointer 接线 + research 节点可注入真 agent。

覆盖两处改造：
  1. `build_graph(index, checkpointer=...)` 把 checkpointer 透传给 `compile()`，
     使运行可按 thread_id 断点恢复（改造前恒为 None，不可恢复）；
  2. `researcher_node` 支持注入「带工具的 agent」worker：
     · 注入且产出非空 → 走 worker（真 agent 路径）
     · 未注入 / 产出为空 / worker 抛异常 → 回退固定检索，保证行为向后兼容

core.py 顶层 import langgraph，而本机未安装该依赖，故先注入最小替身保证可导入；
若 core 仍未就绪则整文件跳过（pytest.importorskip）。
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


# --------------------------------------------------------------------------- #
# 替身
# --------------------------------------------------------------------------- #
class _RecordingGraph:
    """记录 compile 入参，用于断言 checkpointer 是否透传。"""

    def __init__(self, *args, **kwargs):
        self.compile_kwargs: dict = {}

    def add_node(self, *args, **kwargs):
        return self

    def add_edge(self, *args, **kwargs):
        return self

    def add_conditional_edges(self, *args, **kwargs):
        return self

    def compile(self, **kwargs):
        self.compile_kwargs = kwargs
        return {"compiled": True, "kwargs": kwargs}


class _Msg:
    def __init__(self, content: str):
        self.content = content


class _FakeWorker:
    """最小 agent 替身：只实现 ainvoke，记录调用入参。"""

    def __init__(self, out=None, exc: Exception | None = None):
        self.out = out
        self.exc = exc
        self.calls: list[dict] = []

    async def ainvoke(self, payload, config=None):
        self.calls.append({"payload": payload, "config": config})
        if self.exc is not None:
            raise self.exc
        return self.out


class _EmptyRetriever:
    def retrieve(self, _question):
        return []


def _patch_fixed_path(monkeypatch) -> None:
    """把固定检索路径替换成空实现，便于隔离验证回退分支。"""
    monkeypatch.setattr(core, "build_retriever", lambda *a, **k: _EmptyRetriever())

    async def _no_web(_task):
        return []

    monkeypatch.setattr(core, "_web_search", _no_web)


def _state(**extra) -> dict:
    state = core.new_run_state("排查一下这只表为什么计量偏快", "fast", "t-1", object())
    state.update(extra)
    return state


# --------------------------------------------------------------------------- #
# 1. checkpointer 接线
# --------------------------------------------------------------------------- #
def test_build_graph_passes_checkpointer(monkeypatch) -> None:
    """注入的 checkpointer 必须透传给 compile，否则图不可恢复。"""
    monkeypatch.setattr(core, "StateGraph", _RecordingGraph)
    out = core.build_graph(object(), checkpointer="CP")
    assert out["kwargs"]["checkpointer"] == "CP"


def test_build_graph_checkpointer_defaults_to_none(monkeypatch) -> None:
    """不传时保持改造前行为（compile(checkpointer=None)）。"""
    monkeypatch.setattr(core, "StateGraph", _RecordingGraph)
    out = core.build_graph(object())
    assert out["kwargs"]["checkpointer"] is None


# --------------------------------------------------------------------------- #
# 2. research 节点：真 agent 路径
# --------------------------------------------------------------------------- #
def test_research_node_uses_injected_worker(monkeypatch) -> None:
    """注入 worker 且产出非空时，走 agent 路径，不再走固定检索。"""
    _patch_fixed_path(monkeypatch)
    worker = _FakeWorker(out={"messages": [_Msg("证据 A：0.5S 级误差限 ±0.5%")]})
    state = _state(research_worker=worker)

    out = asyncio.run(core.researcher_node(state))

    assert out["research"] == "证据 A：0.5S 级误差限 ±0.5%"
    assert out["evidence"][0]["kind"] == "agent"
    assert len(worker.calls) == 1
    # 检索策略由模型决定，所以只传问题本身，不预置 query
    assert worker.calls[0]["payload"]["messages"][0][1] == state["task"]
    # 迭代上限透传给 worker，防止自主多轮检索失控
    assert worker.calls[0]["config"]["recursion_limit"] == state["max_iterations"]


def test_research_node_accepts_structured_output(monkeypatch) -> None:
    """兼容 response_format 产出的 structured_response。"""
    _patch_fixed_path(monkeypatch)
    worker = _FakeWorker(out={"structured_response": "结构化证据"})
    state = _state(research_worker=worker)

    out = asyncio.run(core.researcher_node(state))
    assert out["research"] == "结构化证据"


# --------------------------------------------------------------------------- #
# 3. 回退路径：未注入 / 产出为空 / 抛异常
# --------------------------------------------------------------------------- #
def test_research_node_falls_back_without_worker(monkeypatch) -> None:
    """未注入 worker 时行为与改造前一致（走固定检索）。"""
    _patch_fixed_path(monkeypatch)
    out = asyncio.run(core.researcher_node(_state()))
    assert "evidence" in out and isinstance(out["research"], str)


def test_research_node_falls_back_when_worker_empty(monkeypatch) -> None:
    """worker 产出为空时回退固定检索，避免整轮无证据。"""
    _patch_fixed_path(monkeypatch)
    worker = _FakeWorker(out={"messages": []})
    out = asyncio.run(core.researcher_node(_state(research_worker=worker)))
    assert out["evidence"] == []  # 固定检索在空库下不产出证据


def test_research_node_survives_worker_exception(monkeypatch) -> None:
    """worker 抛异常不得冒泡，必须回退固定检索。"""
    _patch_fixed_path(monkeypatch)
    worker = _FakeWorker(exc=RuntimeError("agent 炸了"))
    out = asyncio.run(core.researcher_node(_state(research_worker=worker)))
    assert isinstance(out["research"], str)


# --------------------------------------------------------------------------- #
# 4. 工具白名单：取证节点不得越权
# --------------------------------------------------------------------------- #
def test_research_whitelist_only_has_retrieval_tools() -> None:
    """research 只能拿检索类工具，写操作与联网必须排除。"""
    forbidden = {"web_search", "export_audit_log", "calc_meter_error", "build_protocol_frame"}
    assert core.RESEARCH_TOOL_WHITELIST
    assert not (core.RESEARCH_TOOL_WHITELIST & forbidden)


def test_worker_output_text_handles_both_shapes() -> None:
    """取文本要同时兼容 messages 与裸 content 两种返回形态。"""
    assert core._worker_output_text({"messages": [_Msg("A")]}) == "A"
    assert core._worker_output_text({"messages": [_Msg(""), _Msg("B")]}) == "B"
    assert core._worker_output_text(_Msg("C")) == "C"
    assert core._worker_output_text(None) == ""


def test_build_research_worker_degrades_gracefully() -> None:
    """缺依赖时必须返回 None（调用方据此回退），不能抛异常。"""
    worker = core.build_research_worker(object())
    assert worker is None or hasattr(worker, "ainvoke")
