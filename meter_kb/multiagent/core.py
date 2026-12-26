"""企业级多 Agent 协作内核（LangGraph 编排）。

角色分工：
  · Supervisor（调度）：解析任务、决定派发给谁、判断是否需要返工，是唯一的「大脑」；
  · Researcher（检索）：并行执行知识库检索 + 联网搜索两个子任务，聚合去重为证据包；
  · Writer（撰写）：只依据证据包作答，输出结构化草稿（结论 / 依据 / 来源）；
  · Reviewer（评审）：对照证据做事实核查，给出通过 / 返工与具体修改意见。

能力对应平台需求：
  · 任务分发   —— Supervisor 的结构化决策驱动条件路由；
  · 结果聚合   —— Researcher 并行 fan-out 后归并、Supervisor 汇总各角色产出；
  · 协作调度   —— LangGraph 状态机管理迭代次数与终止条件，Reviewer 不通过则回炉 Writer。
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from ..config import LOOP_GUARD, RETRIEVE_MODES
from ..llm import make_chat_llm
from ..loop_guard import LoopGuard, alert
from ..retriever import build_retriever, rerank_documents

AGENT_NAMES = {
    "supervisor": "调度 Agent",
    "researcher": "检索 Agent",
    "writer": "撰写 Agent",
    "reviewer": "评审 Agent",
}


class SupervisorDecision(BaseModel):
    """调度决策：next ∈ research/write/review/finalize/revise。"""

    next: Literal["research", "write", "review", "revise", "finalize"]
    reason: str = ""


class Critique(BaseModel):
    """评审结论。"""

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
    evidence: list
    draft: str
    critique: str
    answer: str
    next: str
    iterations: int
    _index: Any  # 检索节点专用（Milvus 资源不进消息流）
    loop_guard: Any  # 死循环防护器（LoopGuard，按 run 创建）
    loop_signal: Any  # 触发的死循环信号（dict），非空时强制定稿


# 协作事件出口：路由层用 set_event_sink() 绑定到当次运行的队列，SSE 逐条消费；
# 不放进图状态，避免 LangGraph channel 归并与大文本传输开销。
_EVENT_SINK: contextvars.ContextVar[list | None] = contextvars.ContextVar(
    "meter_kb_ma_sink", default=None
)


def set_event_sink(sink: list | None):
    """绑定/解绑当次运行的事件收集队列，返回 token 供 reset 使用。"""
    return _EVENT_SINK.set(sink)


def _emit(state: AgentState, kind: str, agent: str, text: str, **extra) -> None:
    """记录一条协作事件（调度 / 角色起止 / 工具产物 / 评审结论）。"""
    row = {"type": kind, "agent": AGENT_NAMES.get(agent, agent), "text": text,
           "ts": round(time.time(), 3)}
    row.update(extra)
    sink = _EVENT_SINK.get()
    if sink is not None:
        sink.append(row)


# --------------------------------------------------------------------------- #
# 各角色节点
# --------------------------------------------------------------------------- #
def make_supervisor():
    llm = make_chat_llm()
    return llm.with_structured_output(SupervisorDecision)


def make_critic():
    llm = make_chat_llm(temperature=0.0)
    return llm.with_structured_output(Critique)


async def researcher_node(state: AgentState) -> dict:
    """检索 Agent：并行跑知识库 + 联网，聚合为带来源的证据包。"""
    _emit(state, "agent_start", "researcher", "开始并行取证：知识库检索 + 联网搜索")
    task = state["task"]

    def _retrieve() -> list:
        cfg = RETRIEVE_MODES[state["mode"]]
        nodes = build_retriever(state["_index"], state["mode"]).retrieve(task)
        if cfg.use_rerank:
            nodes = rerank_documents(task, nodes, cfg.rerank_top_k)
        else:
            nodes = nodes[: cfg.rerank_top_k or cfg.retrieve_top_k]
        return nodes

    kb_nodes, web_hits = await asyncio.gather(
        asyncio.to_thread(_retrieve),
        _web_search(task),
        return_exceptions=True,
    )
    if isinstance(kb_nodes, Exception):
        _emit(state, "error", "researcher", f"知识库检索异常：{kb_nodes}")
        kb_nodes = []
    if isinstance(web_hits, Exception):
        _emit(state, "warn", "researcher", f"联网搜索不可用：{web_hits}")
        web_hits = []

    evidence = []
    lines: list[str] = []
    for n in kb_nodes[:6]:
        meta = n.node.metadata or {}
        source = meta.get("file_name") or meta.get("source") or "未知"
        text = n.node.text or ""
        evidence.append({"kind": "kb", "score": float(getattr(n, "score", 0) or 0),
                         "source": source, "title": meta.get("title") or "", "text": text})
        lines.append(f"[知识库·{source}] {text}")
    for w in web_hits[:4]:
        evidence.append({"kind": "web", "score": None, "source": w.get("url", ""),
                         "title": w.get("title", ""), "text": w.get("snippet", "")})
        lines.append(f"[联网·{w.get('url', '')}] {w.get('snippet', '')}")

    research = "\n\n".join(lines) if lines else "（未检索到可用证据，将明确说明知识库暂无依据）"
    _emit(state, "tool", "researcher", f"取证完成：知识库 {len(kb_nodes)} 条 / 联网 {len(web_hits)} 条",
           evidence=len(evidence))
    return {"research": research, "evidence": evidence, "messages": [
        {"role": "system", "content": f"[检索证据]\n{research}"}
    ]}


async def _web_search(task: str) -> list[dict]:
    """联网搜索（失败返回空列表，不阻塞主流程）。"""
    import urllib.parse
    import urllib.request

    from ..config import SEARXNG_BASE_URL

    url = f"{SEARXNG_BASE_URL}/search?q={urllib.parse.quote(task)}&format=json"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "meter-kb-multiagent/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return (data.get("results") or [])[:5]
    except Exception:  # noqa: BLE001 联网仅是增强项
        return []


_WRITER_PROMPT = (
    "你是专业撰写 Agent。只依据【检索证据】回答任务，不得补充证据之外的内容；"
    "证据不足时直接说明「知识库暂无相关依据」。按以下结构输出 Markdown：\n"
    "## 结论\n（先给直接答案）\n## 依据\n（逐条列证据，标注来源）\n## 来源\n（文件名或链接）\n"
    "任务：{task}\n\n【检索证据】\n{research}"
)


async def writer_node(state: AgentState) -> dict:
    """撰写 Agent：基于证据生成结构化答案草稿。"""
    _emit(state, "agent_start", "writer", "基于证据包生成草稿")
    llm = make_chat_llm()
    draft = (await llm.ainvoke(_WRITER_PROMPT.format(task=state["task"], research=state["research"]))).content
    _emit(state, "agent_end", "writer", draft[:300], chars=len(draft))
    return {"draft": draft, "messages": [{"role": "assistant", "content": draft}]}


_REVIEW_PROMPT = (
    "你是严格的评审 Agent。请核查「草稿」是否满足：1) 与证据一致、无编造；2) 结论直接回应任务；"
    "3) 来源标注完整。给出 passed(是否通过)、score(0~1)、issues 与 suggestions。\n\n"
    "任务：{task}\n\n【证据】\n{research}\n\n【草稿】\n{draft}"
)


async def reviewer_node(state: AgentState) -> dict:
    """评审 Agent：事实核查，输出通过 / 返工结论。"""
    _emit(state, "agent_start", "reviewer", "对草稿做事实核查")
    critic = make_critic()
    result: Critique = await critic.ainvoke(
        _REVIEW_PROMPT.format(task=state["task"], research=state["research"], draft=state["draft"])
    )
    issues = "；".join(result.issues) if result.issues else "无"
    critique = f"评分 {result.score:.2f}｜{'通过' if result.passed else '需返工'}｜问题：{issues}"
    if result.suggestions:
        critique += "｜建议：" + "；".join(result.suggestions)
    _emit(state, "agent_end", "reviewer", critique, passed=bool(result.passed), score=result.score)
    return {"critique": critique, "messages": [{"role": "system", "content": f"[评审]{critique}"}]}


def _message_text(m: Any) -> str:
    """兼容 LangGraph 归并后的消息对象与 dict 两种形态。"""
    if isinstance(m, dict):
        return str(m.get("content", ""))
    return str(getattr(m, "content", ""))


async def supervisor_node(state: AgentState) -> dict:
    """调度 Agent：首轮决定取证；之后根据评审决定是否返工或定稿。"""
    llm = make_supervisor()
    history = "\n".join(_message_text(m)[:400] for m in state["messages"][-4:])
    prompt = (
        "你是多 Agent 团队的调度者。根据当前进展决定下一步动作：\n"
        "- research：还没有证据，需要先取证；\n"
        "- write：证据充分，可以撰写；\n"
        "- revise：评审未通过，需要按意见返工；\n"
        "- finalize：已有通过评审的答案，定稿结束。\n"
        f"任务：{state['task']}\n\n当前进展：\n{history or '（尚未开始）'}"
    )
    decision: SupervisorDecision = await llm.ainvoke(prompt)
    _emit(state, "dispatch", "supervisor", f"决策 → {decision.next}：{decision.reason}",
           next=decision.next)

    # 死循环防护：每轮调度做一次 observe，命中 critical 时不再派发，直接定稿
    guard = state.get("loop_guard")
    if guard is not None:
        step_no = int(state.get("iterations", 0)) + 1
        ctx_chars = sum(len(_message_text(m)) for m in state.get("messages", [])[-8:])
        sig = guard.observe(
            step_no,
            tool="supervisor",
            output_text=f"{decision.next}|{decision.reason}",
            ctx_chars=ctx_chars,
        )
        if sig is not None:
            alert(sig, ctx_info={"task": state.get("task", ""),
                                 "thread_id": state.get("thread_id", "")})
            if guard.should_abort(sig):
                _emit(state, "warn", "supervisor",
                      f"死循环防护触发（{sig.kind}），强制定稿：{sig.detail}")
                return {
                    "next": "finalize",
                    "iterations": int(state.get("iterations", 0)) + 1,
                    "loop_signal": sig.to_dict(),
                }
    return {"next": decision.next, "iterations": state.get("iterations", 0) + 1}


async def revise_node(state: AgentState) -> dict:
    """返工：携带评审意见重新撰写。"""
    llm = make_chat_llm()
    prompt = (
        "根据评审意见修订下面的草稿，只依据证据，修复指出的问题后输出完整 Markdown 答案。\n\n"
        f"任务：{state['task']}\n\n【证据】\n{state['research']}\n\n"
        f"【原草稿】\n{state['draft']}\n\n【评审意见】\n{state['critique']}"
    )
    draft = (await llm.ainvoke(prompt)).content
    _emit(state, "agent_end", "writer", f"返工完成（{len(draft)} 字）")
    return {"draft": draft, "messages": [{"role": "assistant", "content": draft}]}


async def finalize_node(state: AgentState) -> dict:
    """定稿：把通过评审的草稿作为最终答案输出。"""
    answer = state.get("draft") or state.get("answer") or ""
    _emit(state, "agent_end", "supervisor", f"定稿完成（{len(answer)} 字）", answer=answer)
    return {"answer": answer, "messages": [{"role": "assistant", "content": answer}]}


def _route_after_supervisor(state: AgentState) -> str:
    """Supervisor 决策后的条件路由（含返工次数上限，防止死循环烧 token）。"""
    # 死循环防护触发：不再派发新任务，直接定稿输出已有答案
    if state.get("loop_signal"):
        return "finalize"
    nxt = state.get("next") or "research"
    # 还没有草稿时不得进入评审/定稿，否则 finalize 会输出空答案
    if nxt in ("review", "finalize") and not (state.get("draft") or "").strip():
        return "write"
    if nxt == "revise" and state.get("iterations", 0) >= 3:
        return "finalize"
    return nxt if nxt in ("research", "write", "review", "revise", "finalize") else "research"


def build_graph(index) -> Any:
    """构建多 Agent 协作状态图（每次请求重建，保证使用最新运行时配置）。"""
    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("research", researcher_node)
    builder.add_node("write", writer_node)
    builder.add_node("review", reviewer_node)
    builder.add_node("revise", revise_node)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {"research": "research", "write": "write", "review": "review",
         "revise": "revise", "finalize": "finalize"},
    )
    builder.add_edge("research", "write")
    builder.add_edge("write", "review")
    builder.add_conditional_edges(
        "review",
        lambda s: "supervisor",
        {"supervisor": "supervisor"},
    )
    builder.add_edge("revise", "review")
    # 索引不入图：检索节点从 state["_index"] 读取调用方传入的实例
    return builder.compile()


GRAPH_SCHEMA = {
    "nodes": [
        {"id": "supervisor", "label": "调度 Agent", "desc": "任务解析 / 分发 / 终止决策"},
        {"id": "research", "label": "检索 Agent", "desc": "知识库 + 联网并行取证、聚合去重"},
        {"id": "write", "label": "撰写 Agent", "desc": "仅依据证据生成结构化草稿"},
        {"id": "review", "label": "评审 Agent", "desc": "事实核查、评分、给出返工意见"},
        {"id": "revise", "label": "返工", "desc": "携带评审意见重写，再交评审"},
        {"id": "finalize", "label": "定稿", "desc": "将通过评审的草稿输出为最终答案"},
    ],
    "edges": [
        {"from": "START", "to": "supervisor"},
        {"from": "supervisor", "to": "research", "when": "缺证据"},
        {"from": "supervisor", "to": "write", "when": "证据充分"},
        {"from": "supervisor", "to": "revise", "when": "评审未通过且未达上限"},
        {"from": "supervisor", "to": "finalize", "when": "定稿"},
        {"from": "finalize", "to": "END"},
        {"from": "research", "to": "write"},
        {"from": "write", "to": "review"},
        {"from": "review", "to": "supervisor"},
        {"from": "revise", "to": "review"},
    ],
}


def _build_loop_guard() -> LoopGuard | None:
    """按配置构建死循环防护器；关闭时返回 None（保持旧行为）。"""
    if not LOOP_GUARD.get("enabled", True):
        return None
    guard = LoopGuard(
        max_steps=int(LOOP_GUARD.get("max_steps", 12)),
        max_same_tool=int(LOOP_GUARD.get("max_same_tool", 4)),
        max_same_args=int(LOOP_GUARD.get("max_same_args", 3)),
        timeout_s=float(LOOP_GUARD.get("timeout_s", 180.0)),
        max_output_chars=int(LOOP_GUARD.get("max_output_chars", 20000)),
    )
    guard.start()
    return guard


def new_run_state(task: str, mode: str, thread_id: str, index) -> AgentState:
    """构造初始状态：把 index 挂到 state 的临时字段供检索节点使用。"""
    return {
        "task": task,
        "mode": mode,
        "thread_id": thread_id,
        "messages": [],
        "research": "",
        "evidence": [],
        "draft": "",
        "critique": "",
        "answer": "",
        "next": "",
        "iterations": 0,
        "_index": index,
        "loop_guard": _build_loop_guard(),
        "loop_signal": None,
    }
