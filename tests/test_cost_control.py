"""成本控制集成测试：真实用量记账、模型分级、预算兜底、定稿返回成本。

覆盖：
  · _track_cost 优先读 usage_metadata 的真实 token，其次按字符数 ÷3 估算；
  · 记账同时写 state（total_cost / cost_calls / cost_breakdown）与 CostTracker（预算兜底）；
  · 模型分级：supervisor 走主模型，write / review / revise 走轻量模型，未配轻量模型时回退；
  · 分级开关关闭时全部回主模型；
  · finalize_node 返回 total_cost / cost_calls / cost_breakdown。

core.py 顶层 import langgraph，测试环境未安装该依赖，先注入最小替身。
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _ensure_langgraph() -> None:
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
import meter_kb.config as config  # noqa: E402

QWEN = "Qwen/Qwen2.5-72B-Instruct"
# Qwen2.5-72B：输入 0.60 元/百万 token，输出 1.20 元/百万 token
EXPECT_1000_IN_200_OUT = 1000 / 1_000_000 * 0.60 + 200 / 1_000_000 * 1.20


class FakeMessage:
    """模拟 LangChain AIMessage 的最小对象。"""

    def __init__(self, content: str = "", usage_metadata: dict | None = None,
                 response_metadata: dict | None = None):
        self.content = content
        if usage_metadata is not None:
            self.usage_metadata = usage_metadata
        if response_metadata is not None:
            self.response_metadata = response_metadata


def _state(**overrides) -> dict:
    state = {
        "task": "测试任务",
        "research": "证据",
        "draft": "",
        "cost_ledger": None,
        "cost_tracker": failure.CostTracker(0.5),
        "total_cost": 0.0,
        "cost_calls": 0,
        "cost_breakdown": [],
    }
    state.update(overrides)
    return state


# --------------------------------------------------------------------------- #
# 真实用量记账
# --------------------------------------------------------------------------- #
def test_track_cost_uses_real_usage_metadata():
    state = _state()
    msg = FakeMessage(
        "草稿",
        usage_metadata={
            "input_tokens": 1000,
            "output_tokens": 200,
            "total_tokens": 1200,
            "model_name": QWEN,
        },
    )
    core._track_cost(state, msg, prompt_chars=999999, completion_chars=999999, model=QWEN)

    assert state["cost_calls"] == 1
    assert state["total_cost"] == pytest.approx(EXPECT_1000_IN_200_OUT, abs=1e-9)
    # 真实用量优先：字符数再大也不影响
    assert state["cost_breakdown"][0]["prompt"] == 1000
    assert state["cost_breakdown"][0]["completion"] == 200


def test_track_cost_falls_back_to_chars_when_no_usage():
    state = _state()
    # 3000 字 ÷ 3 = 1000 prompt token；600 字 ÷ 3 = 200 completion token
    core._track_cost(state, None, prompt_chars=3000, completion_chars=600, model=QWEN)

    assert state["total_cost"] == pytest.approx(EXPECT_1000_IN_200_OUT, abs=1e-9)
    assert state["cost_breakdown"][0]["estimatedCalls"] == 1


def test_track_cost_updates_cost_tracker_for_budget():
    tracker = failure.CostTracker(0.0005)
    state = _state(cost_tracker=tracker)
    msg = FakeMessage(usage_metadata={"input_tokens": 1000, "output_tokens": 200,
                                      "model_name": QWEN})
    core._track_cost(state, msg, model=QWEN)

    assert tracker.total == pytest.approx(EXPECT_1000_IN_200_OUT, abs=1e-9)
    assert tracker.exceeded() is True  # 0.00084 > 0.0005，预算兜底能看到真实成本


def test_track_cost_accumulates_multiple_calls():
    state = _state()
    for _ in range(3):
        core._track_cost(
            state,
            FakeMessage(usage_metadata={"input_tokens": 1000, "output_tokens": 200,
                                        "model_name": QWEN}),
            model=QWEN,
        )
    assert state["cost_calls"] == 3
    assert state["total_cost"] == pytest.approx(EXPECT_1000_IN_200_OUT * 3, abs=1e-9)


def test_track_cost_never_raises_on_bad_message():
    state = _state()
    core._track_cost(state, object(), prompt_chars=10, completion_chars=10, model=QWEN)
    assert state["cost_calls"] == 1  # 退化为估算，不抛异常


def test_budget_status_reports_ratio():
    state = _state()
    core._track_cost(state, None, prompt_chars=3000, completion_chars=600, model=QWEN)
    status = state["cost_ledger"].budget_status(0.5)
    assert status["exceeded"] is False
    # budget_status 的 ratio 保留 4 位小数
    assert status["ratio"] == pytest.approx(EXPECT_1000_IN_200_OUT / 0.5, abs=1e-4)


# --------------------------------------------------------------------------- #
# 模型分级
# --------------------------------------------------------------------------- #
def test_role_uses_lite_only_for_lite_roles(monkeypatch):
    monkeypatch.setattr(core, "AGENT_TIERING", {
        "enabled": True, "strong_roles": ["supervisor"], "lite_roles": ["write", "review", "revise"],
    })
    monkeypatch.setitem(config.TOKEN_METER, "lite_model", "Qwen/Qwen2.5-7B-Instruct")

    assert core.role_uses_lite("write") is True
    assert core.role_uses_lite("review") is True
    assert core.role_uses_lite("revise") is True
    assert core.role_uses_lite("supervisor") is False


def test_role_uses_lite_false_without_lite_model(monkeypatch):
    monkeypatch.setattr(core, "AGENT_TIERING", {
        "enabled": True, "strong_roles": ["supervisor"], "lite_roles": ["write"],
    })
    monkeypatch.setitem(config.TOKEN_METER, "lite_model", "")
    assert core.role_uses_lite("write") is False  # 未配轻量模型 → 回退主模型


def test_role_uses_lite_false_when_disabled(monkeypatch):
    monkeypatch.setattr(core, "AGENT_TIERING", {
        "enabled": False, "strong_roles": ["supervisor"], "lite_roles": ["write"],
    })
    monkeypatch.setitem(config.TOKEN_METER, "lite_model", "lite-x")
    assert core.role_uses_lite("write") is False


def test_make_role_llm_routes_to_lite_and_strong(monkeypatch):
    calls: list[str] = []

    class FakeLLM:
        def __init__(self, model: str):
            self.model_name = model

    monkeypatch.setattr(core, "AGENT_TIERING", {
        "enabled": True, "strong_roles": ["supervisor"], "lite_roles": ["write"],
    })
    monkeypatch.setitem(config.TOKEN_METER, "lite_model", "lite-model")
    monkeypatch.setattr(core, "make_lite_llm", lambda **kw: calls.append("lite") or FakeLLM("lite-model"))
    monkeypatch.setattr(core, "make_chat_llm", lambda **kw: calls.append("strong") or FakeLLM(QWEN))

    _, m1 = core.make_role_llm("write")
    _, m2 = core.make_role_llm("supervisor")

    assert calls == ["lite", "strong"]
    assert m1 == "lite-model"
    assert m2 == QWEN


def test_role_model_name_reports_configured_model(monkeypatch):
    monkeypatch.setattr(core, "AGENT_TIERING", {
        "enabled": True, "strong_roles": ["supervisor"], "lite_roles": ["write"],
    })
    monkeypatch.setitem(config.TOKEN_METER, "lite_model", "lite-model")
    monkeypatch.setitem(config.CHAT, "model", QWEN)

    assert core.role_model_name("write") == "lite-model"
    assert core.role_model_name("supervisor") == QWEN


# --------------------------------------------------------------------------- #
# 定稿返回成本
# --------------------------------------------------------------------------- #
def test_finalize_returns_cost_fields():
    out = asyncio.run(
        core.finalize_node({
            "draft": "答案",
            "total_cost": 0.0123,
            "cost_calls": 4,
            "cost_breakdown": [{"model": QWEN, "calls": 4, "cost": 0.0123}],
        })
    )
    assert out["total_cost"] == pytest.approx(0.0123)
    assert out["cost_calls"] == 4
    assert out["cost_breakdown"][0]["model"] == QWEN
    assert out["answer"] == "答案"


def test_new_run_state_has_cost_defaults():
    state = core.new_run_state("任务", "fast", "tid", None)
    assert state["total_cost"] == 0.0
    assert state["cost_calls"] == 0
    assert state["cost_breakdown"] == []
    assert state["cost_ledger"] is not None
