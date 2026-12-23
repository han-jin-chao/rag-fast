"""工业品电商平台多 Agent 协作内核（LangGraph 编排）。

角色分工（对齐 meter_kb.multiagent 的调度/评审闭环，角色换成电商业务）：
  · Supervisor（调度）：解析任务、决定派发给哪个业务 Agent、判断是否返工，是唯一「大脑」；
  · AI 客服 Agent：查知识库 + 商品，回答产品 / 报价 / 交付问题；
  · 素材管理 Agent：解析产品资料，生成宣传文案 / 规格表，产出素材；
  · 销售考核 Agent：读取销售对话，做话术质检、意向打分、业绩统计；
  · 商品维护 Agent：把技术文档参数同步进商品资料；
  · Reviewer（评审）：对业务 Agent 产出做事实 / 质量核查，不通过则回炉。

能力对应平台需求：
  · 任务分发   —— Supervisor 的结构化决策驱动条件路由；
  · 结果聚合   —— 各 Agent 产出统一进 state，Supervisor 汇总；
  · 协作调度   —— LangGraph 状态机管理迭代次数与终止条件。

节点均为同步函数：LangGraph 下 `graph.invoke(...)` 与 `graph.ainvoke(...)` 均可调用。
"""

from __future__ import annotations

import contextvars
import time
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from ..config import AGENT_ROLES
from ..llm import make_chat_llm
from ..retriever import retrieve
from ..tools import build_local_tools

# 业务 Agent 可选角色（supervisor 只能派发到这四个）
BUSINESS_AGENTS = ("service", "material", "assess", "product")

# 调度轮次上限：超过后强制定稿，避免评审-返工死循环
MAX_ITERATIONS = 3


class SupervisorDecision(BaseModel):
    """调度决策：next ∈ service/material/assess/product/revise/finalize。"""

    next: Literal["service", "material", "assess", "product", "revise", "finalize"]
    reason: str = ""


class Critique(BaseModel):
    passed: bool
    score: float = Field(default=0.0, ge=0, le=1)
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class AgentState(TypedDict):
    task: str
    mode: str
    thread_id: str
    messages: Annotated[list, add_messages]
    research: str
    draft: str
    critique: str
    answer: str
    next: str
    iterations: int
    force_finalize: bool  # 迭代达上限后强制定稿
    _index: Any  # 检索节点专用（Milvus 资源不进消息流）


# 协作事件出口：路由层用 set_event_sink() 绑定到当次运行的队列，SSE 逐条消费。
_EVENT_SINK: contextvars.ContextVar[list | None] = contextvars.ContextVar(
    "ecom_kb_ma_sink", default=None
)


def set_event_sink(sink: list | None):
    return _EVENT_SINK.set(sink)


def _emit(state: AgentState, kind: str, agent: str, text: str, **extra) -> None:
    row = {"type": kind, "agent": AGENT_ROLES.get(agent, agent), "text": text,
           "ts": round(time.time(), 3)}
    row.update(extra)
    sink = _EVENT_SINK.get()
    if sink is not None:
        sink.append(row)


# --------------------------------------------------------------------------- #
# 各角色提示词
# --------------------------------------------------------------------------- #
_ROLE_PROMPTS = {
    "service": (
        "你是 AI 客服 Agent。先查知识库与商品资料，再回答客户的产品 / 报价 / 交付 / 资质问题。\n"
        "只依据工具结果与知识库片段，不得编造；信息不足要说明缺口。\n"
        "输出：直接答案 + 关键参数 + 来源（型号 / 文件名）。\n\n任务：{task}\n\n{research}"
    ),
    "material": (
        "你是素材管理 Agent。基于商品资料生成 / 整理素材（宣传文案、规格表、卖点）。\n"
        "只用给定资料，突出参数与认证，不夸大、不编造。\n"
        "输出：素材标题 + 正文，并标注适用型号。\n\n任务：{task}\n\n{research}"
    ),
    "assess": (
        "你是销售考核 Agent。读取销售对话，按话术规范做质检：\n"
        "1) 是否准确回答参数 / 价格 / 交期；2) 是否主动确认需求；3) 客户意向打分（0~1）。\n"
        "输出：逐条问题 + 改进建议 + 意向分。\n\n任务：{task}\n\n{research}"
    ),
    "product": (
        "你是商品维护 Agent。把技术文档 / 用户指令中的参数变更同步进商品资料。\n"
        "只同步明确给出的参数，不确定处标注「需人工确认」。\n"
        "输出：变更清单（参数 | 旧值 | 新值 | 状态）。\n\n任务：{task}\n\n{research}"
    ),
}

_REVIEW_PROMPT = (
    "你是严格的评审 Agent。核查「草稿」是否：1) 与资料一致、无编造；2) 直接回应任务；"
    "3) 结构完整。给出 passed、score(0~1)、issues、suggestions。\n\n"
    "任务：{task}\n\n【资料】\n{research}\n\n【草稿】\n{draft}"
)


# --------------------------------------------------------------------------- #
# 节点（同步）
# --------------------------------------------------------------------------- #
def make_supervisor():
    return make_chat_llm().with_structured_output(SupervisorDecision)


def make_critic():
    return make_chat_llm(temperature=0.0).with_structured_output(Critique)


def _research_for(state: AgentState, query: str) -> str:
    """知识库检索（失败降级为空）。"""
    try:
        nodes = retrieve(state["_index"], query, state["mode"])
    except Exception as exc:  # noqa: BLE001
        _emit(state, "warn", "service", f"知识库检索不可用：{exc}")
        return ""
    lines = []
    for n in nodes[:6]:
        meta = n.node.metadata or {}
        source = meta.get("file_name") or meta.get("source") or "未知"
        lines.append(f"[知识库·{source}] {n.node.text or ''}")
    return "\n\n".join(lines) if lines else "（知识库暂无相关依据）"


def business_node(state: AgentState, role: str) -> dict:
    """通用业务 Agent 节点：取证 → 按需调用工具 → 按角色提示词产出草稿。"""
    _emit(state, "agent_start", role, f"开始处理：{AGENT_ROLES[role]}")
    task = state["task"]
    tools = build_local_tools()

    llm = make_chat_llm().bind_tools(tools)
    research = _research_for(state, task)
    prompt = _ROLE_PROMPTS[role].format(task=task, research=research)

    tool_msgs = []
    for _ in range(2):  # 骨架限制最多两轮工具调用
        resp = llm.invoke(prompt if not tool_msgs else "继续")
        if not getattr(resp, "tool_calls", None):
            break
        for tc in resp.tool_calls:
            fn = next((t for t in tools if t.name == tc["name"]), None)
            if fn:
                out = fn.invoke(tc["args"])
                text = out[0] if isinstance(out, tuple) else str(out)
                research += f"\n[工具·{fn.name}] {text}"
                tool_msgs.append({"role": "system", "content": f"[{fn.name}] {text}"})
        prompt = "继续完成任务（可再次调用工具或直接产出）。"

    draft = make_chat_llm().invoke(
        _ROLE_PROMPTS[role].format(task=task, research=research)
    ).content
    _emit(state, "agent_end", role, draft[:300], chars=len(draft))
    return {"draft": draft, "research": research,
            "messages": [{"role": "assistant", "content": draft}]}


def service_node(state: AgentState) -> dict:
    return business_node(state, "service")


def material_node(state: AgentState) -> dict:
    return business_node(state, "material")


def assess_node(state: AgentState) -> dict:
    return business_node(state, "assess")


def product_node(state: AgentState) -> dict:
    return business_node(state, "product")


def reviewer_node(state: AgentState) -> dict:
    _emit(state, "agent_start", "reviewer", "对草稿做质量核查")
    critic = make_critic()
    result: Critique = critic.invoke(
        _REVIEW_PROMPT.format(task=state["task"], research=state["research"], draft=state["draft"])
    )
    issues = "；".join(result.issues) if result.issues else "无"
    critique = f"评分 {result.score:.2f}｜{'通过' if result.passed else '需返工'}｜问题：{issues}"
    if result.suggestions:
        critique += "｜建议：" + "；".join(result.suggestions)
    _emit(state, "agent_end", "reviewer", critique, passed=bool(result.passed), score=result.score)
    return {"critique": critique, "messages": [{"role": "system", "content": f"[评审]{critique}"}]}


def _message_text(m: Any) -> str:
    if isinstance(m, dict):
        return str(m.get("content", ""))
    return str(getattr(m, "content", ""))


def supervisor_node(state: AgentState) -> dict:
    llm = make_supervisor()
    history = "\n".join(_message_text(m)[:400] for m in state["messages"][-4:])
    prompt = (
        "你是多 Agent 团队的调度者。根据任务与进展决定下一步：\n"
        "- service：客户售前咨询（产品 / 报价 / 交付）；\n"
        "- material：素材生成 / 整理；\n"
        "- assess：销售对话质检 / 考核；\n"
        "- product：商品参数维护 / 同步；\n"
        "- revise：评审未通过，需要返工；\n"
        "- finalize：已有通过评审的产出，定稿。\n"
        f"任务：{state['task']}\n\n当前进展：\n{history or '（尚未开始）'}"
    )
    iterations = state.get("iterations", 0)
    force = iterations >= MAX_ITERATIONS
    if force:
        prompt += (
            f"\n\n注意：已迭代 {iterations} 轮，达到上限。无论草稿是否完美，"
            "本轮必须输出 finalize 定稿。"
        )
    decision: SupervisorDecision = llm.invoke(prompt)
    _emit(state, "dispatch", "supervisor", f"决策 → {decision.next}：{decision.reason}",
           next=decision.next)
    return {
        "next": "finalize" if force else decision.next,
        "iterations": iterations + 1,
        "force_finalize": force,
    }


def revise_node(state: AgentState) -> dict:
    """返工：携带评审意见重写草稿。"""
    llm = make_chat_llm()
    prompt = (
        "根据评审意见修订下面的草稿，只依据资料，修复指出的问题后输出完整内容。\n\n"
        f"任务：{state['task']}\n\n【资料】\n{state['research']}\n\n"
        f"【原草稿】\n{state['draft']}\n\n【评审意见】\n{state['critique']}"
    )
    draft = llm.invoke(prompt).content
    _emit(state, "agent_end", "service", f"返工完成（{len(draft)} 字）")
    return {"draft": draft, "messages": [{"role": "assistant", "content": draft}]}


def finalize_node(state: AgentState) -> dict:
    answer = state.get("draft") or state.get("answer") or ""
    _emit(state, "agent_end", "supervisor", f"定稿完成（{len(answer)} 字）", answer=answer)
    return {"answer": answer, "messages": [{"role": "assistant", "content": answer}]}


def _route_after_supervisor(state: AgentState) -> str:
    if state.get("force_finalize"):
        return "finalize"
    nxt = state.get("next") or "service"
    if nxt in ("finalize",) and not (state.get("draft") or "").strip():
        return "service"
    if nxt == "revise" and state.get("iterations", 0) >= MAX_ITERATIONS:
        return "finalize"
    return nxt if nxt in (*BUSINESS_AGENTS, "revise", "finalize") else "service"


def build_graph(index) -> Any:
    """构建多 Agent 协作状态图（每次请求重建，保证使用最新运行时配置）。"""
    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("service", service_node)
    builder.add_node("material", material_node)
    builder.add_node("assess", assess_node)
    builder.add_node("product", product_node)
    builder.add_node("review", reviewer_node)
    builder.add_node("revise", revise_node)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {name: name for name in (*BUSINESS_AGENTS, "revise", "finalize")},
    )
    for role in BUSINESS_AGENTS:
        builder.add_edge(role, "review")
    builder.add_conditional_edges("review", lambda s: "supervisor", {"supervisor": "supervisor"})
    builder.add_edge("revise", "review")
    builder.add_edge("finalize", END)
    return builder.compile()


GRAPH_SCHEMA = {
    "nodes": [
        {"id": "supervisor", "label": "调度 Agent", "desc": "任务解析 / 分发 / 终止决策"},
        {"id": "service", "label": "AI 客服 Agent", "desc": "知识库 + 商品，答产品 / 报价 / 交付"},
        {"id": "material", "label": "素材管理 Agent", "desc": "生成 / 整理宣传文案与规格表"},
        {"id": "assess", "label": "销售考核 Agent", "desc": "销售对话质检、意向打分"},
        {"id": "product", "label": "商品维护 Agent", "desc": "参数同步进商品资料"},
        {"id": "review", "label": "评审", "desc": "质量核查、评分、返工意见"},
        {"id": "revise", "label": "返工", "desc": "携带评审意见重写"},
        {"id": "finalize", "label": "定稿", "desc": "输出最终结果"},
    ],
    "edges": [
        {"from": "START", "to": "supervisor"},
        {"from": "supervisor", "to": "service", "when": "售前咨询"},
        {"from": "supervisor", "to": "material", "when": "素材生成"},
        {"from": "supervisor", "to": "assess", "when": "销售考核"},
        {"from": "supervisor", "to": "product", "when": "商品维护"},
        {"from": "service", "to": "review"},
        {"from": "material", "to": "review"},
        {"from": "assess", "to": "review"},
        {"from": "product", "to": "review"},
        {"from": "review", "to": "supervisor"},
        {"from": "supervisor", "to": "revise", "when": "评审未通过"},
        {"from": "revise", "to": "review"},
        {"from": "supervisor", "to": "finalize", "when": "定稿"},
        {"from": "finalize", "to": "END"},
    ],
}


def new_run_state(task: str, mode: str, thread_id: str, index) -> AgentState:
    return {
        "task": task, "mode": mode, "thread_id": thread_id, "messages": [],
        "research": "", "draft": "", "critique": "", "answer": "", "next": "",
        "iterations": 0, "_index": index,
    }


__all__ = [
    "build_graph",
    "new_run_state",
    "set_event_sink",
    "GRAPH_SCHEMA",
    "AGENT_ROLES",
]
