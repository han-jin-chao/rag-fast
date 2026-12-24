"""ecom_kb.multiagent.core 多 Agent 协作内核测试。

覆盖：SupervisorDecision 结构校验、MAX_ITERATIONS 定稿逻辑、路由函数各分支、
supervisor / reviewer / finalize / business 节点逻辑（全部用 mock LLM，不发起真实请求）、
知识库检索的降级与异常分支、事件出口（event sink）行为。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import ecom_kb.multiagent.core as core
from ecom_kb.multiagent.core import (
    MAX_ITERATIONS,
    Critique,
    SupervisorDecision,
    _route_after_supervisor,
    _research_for,
    business_node,
    finalize_node,
    new_run_state,
    reviewer_node,
    supervisor_node,
)


# ---------------------------- 测试替身 ---------------------------- #
class _Resp:
    def __init__(self, content: str = "", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []


class _FakeChat:
    def __init__(self, content: str = "草稿"):
        self._content = content
        self.calls = []

    def bind_tools(self, tools):
        return self

    def invoke(self, prompt):
        self.calls.append(prompt)
        return _Resp(self._content)


class _FakeSupervisor:
    def __init__(self, decision: SupervisorDecision):
        self.decision = decision
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.decision


class _FakeCritic:
    def __init__(self, critique: Critique):
        self.critique = critique
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.critique


# ---------------------------- SupervisorDecision ---------------------------- #
def test_supervisor_decision_valid():
    d = SupervisorDecision(next="service")
    assert d.next == "service"
    assert d.reason == ""


def test_supervisor_decision_with_reason():
    d = SupervisorDecision(next="finalize", reason="已定稿")
    assert d.reason == "已定稿"


@pytest.mark.parametrize("bad", ["bogus", "supervisor", "review", ""])
def test_supervisor_decision_invalid_next_raises(bad):
    with pytest.raises(ValidationError):
        SupervisorDecision(next=bad)


def test_max_iterations_constant():
    assert MAX_ITERATIONS == 3


# ---------------------------- new_run_state ---------------------------- #
def test_new_run_state_shape():
    state = new_run_state("任务", "fast", "tid", index=object())
    assert state["task"] == "任务"
    assert state["mode"] == "fast"
    assert state["thread_id"] == "tid"
    assert state["messages"] == []
    assert state["iterations"] == 0
    assert state["_index"] is not None


# ---------------------------- 路由分支 ---------------------------- #
def test_route_force_finalize():
    assert _route_after_supervisor({"force_finalize": True, "next": "service"}) == "finalize"


def test_route_finalize_without_draft_falls_back_to_service():
    assert _route_after_supervisor({"next": "finalize", "draft": ""}) == "service"


def test_route_finalize_with_draft():
    assert _route_after_supervisor({"next": "finalize", "draft": "内容"}) == "finalize"


def test_route_revise_at_limit_goes_finalize():
    state = {"next": "revise", "iterations": MAX_ITERATIONS}
    assert _route_after_supervisor(state) == "finalize"


def test_route_revise_below_limit():
    state = {"next": "revise", "iterations": 1}
    assert _route_after_supervisor(state) == "revise"


@pytest.mark.parametrize("nxt", ["service", "material", "assess", "product"])
def test_route_business_agents(nxt):
    assert _route_after_supervisor({"next": nxt}) == nxt


def test_route_unknown_next_defaults_service():
    assert _route_after_supervisor({"next": "xyz"}) == "service"


def test_route_missing_next_defaults_service():
    assert _route_after_supervisor({}) == "service"


# ---------------------------- supervisor_node ---------------------------- #
def test_supervisor_node_normal(monkeypatch):
    fake = _FakeSupervisor(SupervisorDecision(next="material", reason="生成素材"))
    monkeypatch.setattr(core, "make_supervisor", lambda: fake)
    state = {"task": "做素材", "messages": [], "iterations": 0}
    result = supervisor_node(state)
    assert result["next"] == "material"
    assert result["force_finalize"] is False
    assert result["iterations"] == 1


def test_supervisor_node_force_finalize_at_limit(monkeypatch):
    fake = _FakeSupervisor(SupervisorDecision(next="service", reason="忽略"))
    monkeypatch.setattr(core, "make_supervisor", lambda: fake)
    state = {"task": "做素材", "messages": [], "iterations": MAX_ITERATIONS}
    result = supervisor_node(state)
    assert result["next"] == "finalize"
    assert result["force_finalize"] is True
    assert result["iterations"] == MAX_ITERATIONS + 1
    assert "达到上限" in fake.prompts[0]


# ---------------------------- reviewer_node ---------------------------- #
def test_reviewer_node_passed(monkeypatch):
    critique = Critique(passed=True, score=0.9, issues=["格式"], suggestions=["补充来源"])
    monkeypatch.setattr(core, "make_critic", lambda: _FakeCritic(critique))
    state = {"task": "t", "research": "r", "draft": "d"}
    result = reviewer_node(state)
    assert "0.90" in result["critique"]
    assert "通过" in result["critique"]
    assert "格式" in result["critique"]
    assert "补充来源" in result["critique"]
    assert result["messages"][0]["content"].startswith("[评审]")


def test_reviewer_node_failed(monkeypatch):
    critique = Critique(passed=False, score=0.2, issues=[])
    monkeypatch.setattr(core, "make_critic", lambda: _FakeCritic(critique))
    result = reviewer_node({"task": "t", "research": "r", "draft": "d"})
    assert "需返工" in result["critique"]
    assert "无" in result["critique"]  # 无问题时占位


# ---------------------------- finalize_node ---------------------------- #
def test_finalize_node_from_draft():
    result = finalize_node({"draft": "最终答案", "answer": ""})
    assert result["answer"] == "最终答案"


def test_finalize_node_from_answer_when_no_draft():
    result = finalize_node({"draft": "", "answer": "备选答案"})
    assert result["answer"] == "备选答案"


def test_finalize_node_empty():
    assert finalize_node({"draft": "", "answer": ""})["answer"] == ""


# ---------------------------- _research_for ---------------------------- #
def test_research_for_formats_nodes(monkeypatch):
    class _N:
        class node:  # noqa: N801
            text = "正文"
            metadata = {"file_name": "手册.pdf"}

    monkeypatch.setattr(core, "retrieve", lambda index, query, mode: [_N()])
    out = _research_for({"_index": object(), "mode": "fast"}, "问题")
    assert "[知识库·手册.pdf] 正文" in out


def test_research_for_empty_returns_placeholder(monkeypatch):
    monkeypatch.setattr(core, "retrieve", lambda *a, **k: [])
    assert _research_for({"_index": object(), "mode": "fast"}, "q") == "（知识库暂无相关依据）"


def test_research_for_exception_returns_empty(monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("milvus down")

    monkeypatch.setattr(core, "retrieve", _boom)
    assert _research_for({"_index": object(), "mode": "fast"}, "q") == ""


# ---------------------------- business_node ---------------------------- #
def test_business_node_with_mocks(monkeypatch):
    monkeypatch.setattr(core, "build_local_tools", lambda: [])
    monkeypatch.setattr(core, "make_chat_llm", lambda *a, **k: _FakeChat("客服草稿"))
    monkeypatch.setattr(core, "retrieve", lambda *a, **k: [])
    state = {"task": "客户问价格", "_index": object(), "mode": "fast"}
    result = business_node(state, "service")
    assert result["draft"] == "客服草稿"
    assert "（知识库暂无相关依据）" in result["research"]
    assert result["messages"][0]["role"] == "assistant"


# ---------------------------- event sink ---------------------------- #
def test_event_sink_collects_events(monkeypatch):
    sink = []
    token = core.set_event_sink(sink)
    try:
        monkeypatch.setattr(core, "make_supervisor",
                            lambda: _FakeSupervisor(SupervisorDecision(next="service")))
        supervisor_node({"task": "t", "messages": [], "iterations": 0})
        finalize_node({"draft": "x", "answer": ""})
    finally:
        core.set_event_sink(None)
    kinds = [e["type"] for e in sink]
    assert "dispatch" in kinds
    assert "agent_end" in kinds
    # token 仅用于确保 set_event_sink 可正常返回
    assert token is not None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))