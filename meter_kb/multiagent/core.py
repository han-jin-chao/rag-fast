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
import functools
import json
import time
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from ..config import (
    AGENT_FAILURE,
    AGENT_TIERING,
    HITL,
    LOOP_GUARD,
    LOOP_GUARD_PROFILE,
    RETRIEVE_MODES,
)
from ..llm import make_chat_llm, make_lite_llm
from ..loop_guard import LoopGuard, alert, recover_strategy
from ..retriever import build_retriever, rerank_documents
from ..usage import CostLedger, extract_usage

# --------------------------------------------------------------------------- #
# 三层错误处理依赖：优先用 failure.py（由另一 agent 实现）；未落盘时用同签名最小占位，
# 保证 core.py 可独立导入、图可运行。占位语义与契约一致，failure.py 落盘后自动替换。
# --------------------------------------------------------------------------- #
try:
    from .failure import (  # noqa: F401
        MAX_RETRIES,
        DEFAULT_MAX_ITERATIONS,
        DEFAULT_COST_LIMIT,
        FailureRecord,
        RetryPolicy,
        CostTracker,
        classify_failure,
        node_guard,
        build_failure_summary,
        failure_to_llm_text,
        decide_failure_action,
    )

    FAILURE_BACKEND = "failure"
except ImportError:  # failure.py 尚未落盘：同签名最小占位（语义与 failure.py 对齐）
    FAILURE_BACKEND = "placeholder"
    MAX_RETRIES = 2
    DEFAULT_MAX_ITERATIONS = 10
    DEFAULT_COST_LIMIT = 0.5

    @dataclass
    class FailureRecord:  # type: ignore[no-redef]
        agent: str
        error_type: str
        message: str
        attempt: int
        at: str
        recoverable: bool = True
        action: str = "retry"

        def to_dict(self) -> dict:
            return {"agent": self.agent, "error_type": self.error_type,
                    "message": self.message, "attempt": self.attempt, "at": self.at,
                    "recoverable": self.recoverable, "action": self.action}

    class RetryPolicy:  # type: ignore[no-redef]
        def __init__(self, max_retries: int = MAX_RETRIES):
            self.max_retries = int(max_retries)
            self._attempts: dict[str, int] = {}

        def can_retry(self, agent: str) -> bool:
            # 已尝试次数 <= max_retries：max_retries=2 即「首次 + 2 次重试」
            return self.attempts(agent) <= self.max_retries

        def next_attempt(self, agent: str) -> int:
            n = self._attempts.get(agent, 0) + 1
            self._attempts[agent] = n
            return n

        def attempts(self, agent: str) -> int:
            return self._attempts.get(agent, 0)

        def reset(self, agent: str | None = None) -> None:
            if agent is None:
                self._attempts.clear()
            else:
                self._attempts.pop(agent, None)

    class CostTracker:  # type: ignore[no-redef]
        def __init__(self, limit: float = DEFAULT_COST_LIMIT):
            self.limit = float(limit)
            self._total = 0.0

        def add(self, amount: float) -> float:
            self._total += float(amount or 0.0)
            return self._total

        @property
        def total(self) -> float:
            return self._total

        def exceeded(self) -> bool:
            return self.limit > 0 and self._total >= self.limit

    def classify_failure(exc: Any) -> tuple:  # type: ignore[misc]
        text = f"{type(exc).__name__} {exc}".lower()
        if "timeout" in text or "超时" in text:
            return "timeout", True
        if "connect" in text or "network" in text or "连接" in text:
            return "network", True
        return "unknown", True

    def node_guard(agent_name: str):  # type: ignore[misc]
        """节点级 try-catch：异常写入 state.errors，图回到 supervisor，不崩整图。"""

        def decorator(func):
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                try:
                    return await func(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001 单节点失败不得崩整图
                    state = args[0] if args else kwargs.get("state")
                    error_type, recoverable = classify_failure(exc)
                    attempt = 1
                    if state is not None and state.get("retry_policy") is not None:
                        attempt = int(state["retry_policy"].next_attempt(agent_name))
                    record = FailureRecord(
                        agent=agent_name, error_type=error_type, message=str(exc)[:300],
                        attempt=attempt, at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                        recoverable=recoverable,
                    )
                    errors = list(state.get("errors") or []) if state is not None else []
                    errors.append(record.to_dict())
                    _emit(state, "error", agent_name, f"节点异常：{record.message}")
                    return {"errors": errors, "next": "supervisor",
                            "last_error": record.to_dict()}

            return wrapper

        return decorator

    def build_failure_summary(errors: list) -> str:  # type: ignore[misc]
        if not errors:
            return "（无失败记录）"
        return "；".join(
            f"{e.get('agent')}/{e.get('error_type')}" for e in errors if isinstance(e, dict)
        )

    def failure_to_llm_text(errors: list) -> str:  # type: ignore[misc]
        if not errors:
            return ""
        return "；".join(
            f"节点 {e.get('agent')} 第{e.get('attempt')}次失败：{e.get('error_type')}"
            for e in errors if isinstance(e, dict)
        )

    def decide_failure_action(record, retry_policy, iterations, max_iterations,
                              cost_tracker=None) -> dict:  # type: ignore[misc]
        agent = str(getattr(record, "agent", "") or "")
        if cost_tracker is not None and getattr(cost_tracker, "exceeded", lambda: False)():
            return {"action": "terminate", "reason": "累计成本超限",
                    "next": "finalize", "target_agent": agent}
        if iterations >= int(max_iterations or DEFAULT_MAX_ITERATIONS):
            return {"action": "terminate", "reason": "达到最大轮次",
                    "next": "finalize", "target_agent": agent}
        if not getattr(record, "recoverable", True):
            return {"action": "terminate",
                    "reason": f"不可恢复错误：{getattr(record, 'error_type', '')}",
                    "next": "finalize", "target_agent": agent}
        if retry_policy is not None and retry_policy.can_retry(agent):
            return {"action": "retry",
                    "reason": f"可恢复错误，第 {getattr(record, 'attempt', 1)} 次尝试",
                    "next": agent, "target_agent": agent}
        return {"action": "skip", "reason": "超过最大重试次数，跳过该节点",
                "next": "write", "target_agent": agent}

AGENT_NAMES = {
    "supervisor": "调度 Agent",
    "researcher": "检索 Agent",
    "writer": "撰写 Agent",
    "reviewer": "评审 Agent",
}


class SupervisorDecision(BaseModel):
    """调度决策：next ∈ research/write/review/finalize/revise/retry/terminate。"""

    next: Literal["research", "write", "review", "revise", "finalize", "retry", "terminate"]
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
    research_worker: Any  # 可选：注入的「真 agent」worker（deep 模式）
    loop_guard: Any  # 死循环防护器（LoopGuard，按 run 创建）
    loop_signal: Any  # 触发的死循环信号（dict），非空时强制定稿
    intent: str  # 任务意图（FAULT_DIAGNOSIS 等），用于选择防护档位
    partial_result: Any  # 部分结果（dict，可序列化），触发 critical 时写入
    partial_object: Any  # PartialResult 实例，供定稿节点渲染 finalize_message
    # —— 三层错误处理（纯加法）——
    errors: list  # FailureRecord.to_dict() 列表
    retry_policy: Any  # RetryPolicy 实例（不进消息流）
    cost_tracker: Any  # CostTracker 实例
    max_iterations: int  # 全局最大迭代次数
    failure_summary: str  # 最近一次失败摘要（给 Supervisor 看）
    termination_reason: str  # terminate 时写入
    handled_errors: int  # 已决策过的错误条数（避免同一错误反复决策）
    degraded: bool  # skip 降级标记：报告须标注「信息有限」
    # —— 成本控制 ——
    total_cost: float  # 本次运行累计成本（元，真实用量优先、估算兜底）
    cost_calls: int  # 本次运行 LLM 调用次数
    cost_breakdown: list  # 按模型拆分的成本明细
    cost_ledger: Any  # CostLedger 实例（不进消息流）
    # —— 人在回路（HITL：LangGraph interrupt + checkpointer 真挂起-恢复）——
    hitl_enabled: bool  # 本次运行是否启用人工作业闸门
    hitl_rounds: int  # 已询问轮次（上限 HITL["max_rounds"]，防止无限挂起）
    hitl_payload: Any  # 最近一次挂起时的问题载荷（dict）
    hitl_decision: Any  # 人工决策（dict：action/note）
    hitl_history: list  # 决策审计轨迹


# 协作事件出口：路由层用 set_event_sink() 绑定到当次运行的队列，SSE 逐条消费；
# 不放进图状态，避免 LangGraph channel 归并与大文本传输开销。
_EVENT_SINK: contextvars.ContextVar[list | None] = contextvars.ContextVar(
    "meter_kb_ma_sink", default=None
)


def set_event_sink(sink: list | None):
    """绑定/解绑当次运行的事件收集队列，返回 token 供 reset 使用。"""
    return _EVENT_SINK.set(sink)


# 运行时资源（索引 / 守卫 / 账本）不可序列化，checkpointer 落盘时会被剥离为 None。
# 恢复执行时通过 set_runtime() 重新注入，节点用 _res() 优先读 state、缺失时回退到运行时。
_RUNTIME: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "meter_kb_ma_runtime", default=None
)


def set_runtime(resources: dict | None):
    """绑定/解绑当次运行的资源，返回 token 供 reset 使用。"""
    return _RUNTIME.set(resources)


def _res(state: AgentState, key: str) -> Any:
    """读取运行时资源：state 里有值用 state，缺失（恢复后）则回退到上下文。"""
    value = state.get(key)
    if value is not None:
        return value
    runtime = _RUNTIME.get()
    return runtime.get(key) if runtime else None


def _emit(state: AgentState, kind: str, agent: str, text: str, **extra) -> None:
    """记录一条协作事件（调度 / 角色起止 / 工具产物 / 评审结论）。"""
    row = {"type": kind, "agent": AGENT_NAMES.get(agent, agent), "text": text,
           "ts": round(time.time(), 3)}
    row.update(extra)
    sink = _EVENT_SINK.get()
    if sink is not None:
        sink.append(row)


def _track_cost(state: AgentState, message=None, prompt_chars: int = 0,
                completion_chars: int = 0, model: str = "") -> None:
    """记一笔 LLM 成本：优先用真实 usage，拿不到才按字符数/3 估算。

    · 账本（CostLedger）按模型拆分，写回 state["total_cost"] / cost_calls / cost_breakdown；
    · 同时累加到三层容错的 CostTracker，让 cost_limit 兜底用的是真实成本；
    · 任何异常都吞掉：成本核算失败绝不能让回答失败。
    """
    if state is None:
        return
    try:
        ledger = _res(state, "cost_ledger")
        if ledger is None:
            ledger = CostLedger()
            state["cost_ledger"] = ledger
        usage = extract_usage(message) if message is not None else None
        record = ledger.add(
            usage,
            fallback_prompt=prompt_chars,
            fallback_completion=completion_chars,
            model=model or (usage.model if usage is not None else ""),
        )
        state["total_cost"] = ledger.total
        state["cost_calls"] = ledger.calls
        state["cost_breakdown"] = ledger.breakdown()
        tracker = _res(state, "cost_tracker")
        if tracker is not None and hasattr(tracker, "add"):
            tracker.add(record["cost"])
    except Exception:  # noqa: BLE001 成本核算失败不影响主流程
        pass


# --------------------------------------------------------------------------- #
# 模型分级：强推理环节用主模型，写作 / 评审 / 返工用轻量模型（可回退）
# --------------------------------------------------------------------------- #
def role_uses_lite(role: str) -> bool:
    """该角色是否走轻量模型：分级开启 且 角色在 lite_roles 里 且 配了 lite_model。"""
    if not AGENT_TIERING.get("enabled", True):
        return False
    if role not in (AGENT_TIERING.get("lite_roles") or []):
        return False
    from ..config import TOKEN_METER

    return bool((TOKEN_METER.get("lite_model") or "").strip())


def role_model_name(role: str) -> str:
    """该角色实际使用的模型名（用于记账，不发起调用）。"""
    from ..config import CHAT, TOKEN_METER

    if role_uses_lite(role):
        return str(TOKEN_METER.get("lite_model") or CHAT["model"])
    return str(CHAT["model"])


def make_role_llm(role: str, temperature: float | None = None):
    """按角色取模型：supervisor 等强推理角色用主模型，write/review/revise 用轻量模型。"""
    temp = 0.0 if temperature is None else float(temperature)
    if role_uses_lite(role):
        llm = make_lite_llm(temperature=temp)
    else:
        llm = make_chat_llm(temperature=temp)
    model = getattr(llm, "model_name", "") or getattr(llm, "model", "") or ""
    return llm, str(model)


# --------------------------------------------------------------------------- #
# 各角色节点
# --------------------------------------------------------------------------- #
def make_supervisor():
    llm, _ = make_role_llm("supervisor", temperature=0.1)
    return llm.with_structured_output(SupervisorDecision)


def make_critic():
    llm, _ = make_role_llm("review", temperature=0.0)
    return llm.with_structured_output(Critique)


# research 节点可使用的工具白名单：只给检索类，避免取证环节越权调用写工具
RESEARCH_TOOL_WHITELIST = frozenset({
    "search_meter_kb",
    "list_related_files",
    "search_fault_cases",
    "compare_documents",
    "recommend_meter_model",
})

_RESEARCH_WORKER_PROMPT = (
    "你是检索取证 Agent。请只依据给定工具获取证据，不要凭记忆作答。\n"
    "你可以多次调用检索工具、更换检索词，也可以对比多份文档；"
    "证据不足时明确说明「知识库暂无相关依据」。\n"
    "输出：先给一段可直接作为写作依据的证据摘要（保留关键数字与原文表述），"
    "再逐条列出证据来源（文件名或 URL）。"
)


def build_research_worker(index, mode: str = "fast"):
    """构造 research 节点的「真 agent」worker：带检索工具，可自主决定查几次。

    langchain 为可选依赖，导入失败或工具集为空时返回 None；
    调用方不注入 worker 即回退到固定检索路径，行为与改造前一致。
    """
    try:
        from langchain.agents import create_agent

        from meter_kb.agent import build_toolset
    except Exception:  # noqa: BLE001 缺依赖时静默回退
        return None
    try:
        tools = [
            t for t in build_toolset(index, mode=mode)
            if getattr(t, "name", "") in RESEARCH_TOOL_WHITELIST
        ]
        if not tools:
            return None
        llm, _ = make_role_llm("research")
        return create_agent(llm, tools=tools, system_prompt=_RESEARCH_WORKER_PROMPT)
    except Exception:  # noqa: BLE001 构造失败同样回退
        return None


def _worker_output_text(out: Any) -> str:
    """从 agent 输出里取证据文本：兼容 structured_response / messages 两种形态。"""
    if isinstance(out, dict):
        structured = out.get("structured_response")
        if isinstance(structured, str) and structured.strip():
            return structured.strip()
        for msg in reversed(out.get("messages") or []):
            content = (
                msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
            )
            if isinstance(content, str) and content.strip():
                return content.strip()
    text = getattr(out, "content", None)
    return text.strip() if isinstance(text, str) else ""


async def _research_with_worker(state: AgentState, worker: Any) -> dict | None:
    """research 走「真 agent」：模型自己决定检索几次、用什么 query。

    产出为空时返回 None，由调用方回退固定检索，避免整轮无证据。
    """
    task = state["task"]
    _emit(state, "agent_start", "researcher", "Agent 取证：模型自主决定检索策略")
    limit = int(state.get("max_iterations") or DEFAULT_MAX_ITERATIONS)
    out = await worker.ainvoke(
        {"messages": [("user", task)]},
        config={"recursion_limit": limit},
    )
    text = _worker_output_text(out)
    if not text:
        _emit(state, "warn", "researcher", "Agent 取证未产出内容，回退固定检索")
        return None
    _emit(state, "agent_end", "researcher", text[:300], chars=len(text))
    _track_cost(state, len(task), len(text))
    return {
        "research": text,
        "evidence": [{"kind": "agent", "source": "research_worker", "text": text[:500]}],
        "messages": [{"role": "system", "content": f"[检索证据]\n{text}"}],
    }


async def researcher_node(state: AgentState) -> dict:
    """检索节点：优先走注入的「真 agent」worker；未注入时回退固定检索。"""
    worker = _res(state, "research_worker")
    if worker is not None:
        try:
            result = await _research_with_worker(state, worker)
        except Exception as exc:  # noqa: BLE001 worker 异常不阻断主链路
            _emit(state, "error", "researcher", f"Agent 取证异常，回退固定检索：{exc}")
            result = None
        if result is not None:
            return result

    _emit(state, "agent_start", "researcher", "开始并行取证：知识库检索 + 联网搜索")
    task = state["task"]

    def _retrieve() -> list:
        # mode 归一：ChatRequest 允许 auto，但 RETRIEVE_MODES 只有 fast/deep。
        # 直接把 auto 传进去会 KeyError → 检索节点异常 → 定稿只能写「知识库暂无相关依据」。
        # 实测「DL/T 645 和 698 的区别」就是这么失败的（知识库其实有 03-DL645通信100问.md）。
        retrieve_mode = state["mode"] if state["mode"] in RETRIEVE_MODES else "deep"
        cfg = RETRIEVE_MODES[retrieve_mode]
        nodes = build_retriever(_res(state, "_index"), retrieve_mode).retrieve(task)
        if cfg.use_rerank:
            nodes = rerank_documents(task, nodes, cfg.rerank_top_k)
        nodes = nodes[: cfg.context_k]
        return nodes

    # 取证顺序：先知识库，命中就不再联网。
    # 实测对比类问题（DL/T 645 vs 698）会并行发起联网，抓回一堆仿冒站点
    # （cn-dlsite.com 之类）并污染定稿；域内问题应当只用知识库，只有知识库空了才联网兜底。
    kb_nodes = await asyncio.to_thread(_retrieve)
    if isinstance(kb_nodes, Exception):
        _emit(state, "error", "researcher", f"知识库检索异常：{kb_nodes}")
        kb_nodes = []

    web_hits: list[dict] = []
    if not kb_nodes:
        _emit(state, "warn", "researcher", "知识库无命中，回退联网搜索")
        try:
            web_hits = await _web_search(task)
        except Exception as exc:  # noqa: BLE001 联网失败不阻断主链路
            _emit(state, "warn", "researcher", f"联网搜索不可用：{exc}")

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
    _track_cost(state, len(task), len(research))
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
    """撰写 Agent：基于证据生成结构化答案草稿（默认走轻量模型）。"""
    _emit(state, "agent_start", "writer", "基于证据包生成草稿")
    llm, model = make_role_llm("write", temperature=0.1)
    prompt = _WRITER_PROMPT.format(task=state["task"], research=state["research"])
    if state.get("degraded"):
        prompt += (
            "\n\n【重要】本次执行中检索阶段已被跳过（部分失败），证据不完整。"
            "必须在开头用一行标注「> ⚠️ 信息有限：检索阶段失败，以下结论仅基于已有资料」，"
            "并在「依据」末尾列出缺失的证据类别，不得用推测填补。"
        )
    msg = await llm.ainvoke(prompt)
    draft = msg.content
    _track_cost(state, msg, prompt_chars=len(prompt), completion_chars=len(draft), model=model)
    _emit(state, "agent_end", "writer", draft[:300], chars=len(draft), model=model)
    return {"draft": draft, "messages": [{"role": "assistant", "content": draft}]}


_REVIEW_PROMPT = (
    "你是严格的评审 Agent。请核查「草稿」是否满足：1) 与证据一致、无编造；2) 结论直接回应任务；"
    "3) 来源标注完整。给出 passed(是否通过)、score(0~1)、issues 与 suggestions。\n\n"
    "任务：{task}\n\n【证据】\n{research}\n\n【草稿】\n{draft}"
)


async def reviewer_node(state: AgentState) -> dict:
    """评审 Agent：事实核查，输出通过 / 返工结论（默认走轻量模型）。"""
    _emit(state, "agent_start", "reviewer", "对草稿做事实核查")
    critic = make_critic()
    prompt = _REVIEW_PROMPT.format(
        task=state["task"], research=state["research"], draft=state["draft"]
    )
    result: Critique = await critic.ainvoke(prompt)
    issues = "；".join(result.issues) if result.issues else "无"
    critique = f"评分 {result.score:.2f}｜{'通过' if result.passed else '需返工'}｜问题：{issues}"
    if result.suggestions:
        critique += "｜建议：" + "；".join(result.suggestions)
    # 结构化输出拿不到 usage，按字符估算（真实用量由 token 中台的 callback 记录）
    _track_cost(state, prompt_chars=len(prompt), completion_chars=len(critique),
                model=role_model_name("review"))
    _emit(state, "agent_end", "reviewer", critique, passed=bool(result.passed), score=result.score)
    return {"critique": critique, "messages": [{"role": "system", "content": f"[评审]{critique}"}]}


def _message_text(m: Any) -> str:
    """兼容 LangGraph 归并后的消息对象与 dict 两种形态。"""
    if isinstance(m, dict):
        return str(m.get("content", ""))
    return str(getattr(m, "content", ""))


def _last_failure_record(errors: list):
    """从 errors 取最近一条失败记录；dict 形态重建为 FailureRecord 以适配 decide_failure_action。"""
    if not errors:
        return None
    last = errors[-1]
    if isinstance(last, dict):
        try:
            return FailureRecord(**last)
        except Exception:  # noqa: BLE001 字段不匹配时原样返回
            return last
    return last


async def supervisor_node(state: AgentState) -> dict:
    """调度 Agent：首轮决定取证；之后根据评审决定是否返工或定稿。

    三层错误处理：全局 max_iterations / cost_limit 兜底 + 感知 error 决策（重试 / 跳过 / 终止）。
    """
    iterations = int(state.get("iterations", 0) or 0)
    max_iterations = int(state.get("max_iterations") or DEFAULT_MAX_ITERATIONS)

    # 演示模式：任务含 "#hitl" 标记时，首轮取证/撰写/评审后强制进入人工闸门。
    # 放在兜底①之前、且要求 iterations>=1（此时已有草稿），保证演示有可确认的内容。
    if (
        HITL.get("demo_mode")
        and iterations >= 1
        and "#hitl" in (state.get("task") or "")
    ):
        reason = "演示模式：任务含 #hitl 标记，强制进入人工闸门"
        _emit(state, "terminate", "supervisor", reason)
        return {"next": "finalize", "iterations": iterations + 1,
                "termination_reason": reason}

    # 全局兜底①：迭代次数超限 → 终止并定稿
    if iterations >= max_iterations:
        reason = f"达到最大迭代次数（{max_iterations}）"
        _emit(state, "terminate", "supervisor", f"全局兜底触发：{reason}，定稿结束")
        return {"next": "finalize", "iterations": iterations + 1, "termination_reason": reason}

    # 全局兜底②：累计成本超限 → 终止并定稿
    tracker = _res(state, "cost_tracker")
    if tracker is not None and getattr(tracker, "exceeded", lambda: False)():
        reason = f"累计成本超过上限（{getattr(tracker, 'limit', 0)} 元）"
        _emit(state, "terminate", "supervisor", f"全局兜底触发：{reason}，定稿结束")
        return {"next": "finalize", "iterations": iterations + 1, "termination_reason": reason}

    llm = make_supervisor()
    history = "\n".join(_message_text(m)[:400] for m in state["messages"][-4:])
    errors = state.get("errors") or []
    fail_block = ""
    if errors:
        try:
            fail_text = failure_to_llm_text(errors[-5:])
        except Exception:  # noqa: BLE001 失败摘要渲染失败不影响调度
            fail_text = ""
        fail_block = (
            "\n\n【失败记录（最近 5 条）】\n"
            f"{fail_text}\n"
            "有节点失败时，优先选择重试（最多 2 次）或跳过该阶段用已有信息继续，不要虚构内容。"
        )
    prompt = (
        "你是多 Agent 团队的调度者。根据当前进展决定下一步动作：\n"
        "- research：还没有证据，需要先取证；\n"
        "- write：证据充分，可以撰写；\n"
        "- revise：评审未通过，需要按意见返工；\n"
        "- finalize：已有通过评审的答案，定稿结束。\n"
        f"任务：{state['task']}\n\n当前进展：\n{history or '（尚未开始）'}"
        f"{fail_block}"
    )
    decision: SupervisorDecision
    try:
        decision = await llm.ainvoke(prompt)
    except Exception as exc:  # 节点异常：仍记一次 observe（error=），再抛出保持原行为
        _observe_guard(
            _res(state, "loop_guard"),
            iterations + 1,
            tool="supervisor",
            ctx_chars=sum(len(_message_text(m)) for m in state.get("messages", [])[-8:]),
            error=f"{type(exc).__name__}: {exc}",
        )
        raise
    _emit(state, "dispatch", "supervisor", f"决策 → {decision.next}：{decision.reason}",
           next=decision.next)
    # 结构化输出不返回 usage：按字符估算记账（真实用量仍由 token 中台 callback 采集）
    _track_cost(state, prompt_chars=len(prompt), completion_chars=len(decision.reason),
                model=role_model_name("supervisor"))

    # 死循环防护：每轮调度（含失败处置轮）各做一次 observe，命中 critical 时不再派发，直接定稿
    guard = _res(state, "loop_guard")
    if guard is not None:
        step_no = iterations + 1
        ctx_chars = sum(len(_message_text(m)) for m in state.get("messages", [])[-8:])
        sig = _observe_guard(
            guard,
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
                patch: dict = {
                    "next": "finalize",
                    "iterations": iterations + 1,
                    "loop_signal": sig.to_dict(),
                }
                # 触发 critical（且非「重置上下文后继续」的场景）时，同步生成「部分结果」
                # （已收集事实 + 证据 + 缺口 + 下一步），不硬编答案；
                # finalize 节点据此输出 finalize_message
                strategy = recover_strategy(sig)
                if strategy.get("action") != "reset_context" and LOOP_GUARD.get(
                    "partial_result_enabled", True
                ):
                    partial = _build_partial(state, guard, sig)
                    if partial is not None:
                        patch["partial_result"] = partial.to_dict()
                        patch["partial_object"] = partial
                return patch

    # 感知 error 决策：出现新错误时优先按失败策略处置（重试 / 跳过 / 终止）
    handled = int(state.get("handled_errors", 0) or 0)
    if len(errors) > handled:
        try:
            summary = build_failure_summary(errors[-5:])
        except Exception:  # noqa: BLE001
            summary = ""
        base = {"iterations": iterations + 1, "handled_errors": len(errors),
                "failure_summary": summary}
        outcome = None
        try:
            outcome = decide_failure_action(
                _last_failure_record(errors),
                _res(state, "retry_policy"), iterations, max_iterations, tracker,
            )
        except Exception:  # noqa: BLE001 决策失败不阻塞主流程
            outcome = None
        if outcome:
            action = str(outcome.get("action") or "")
            target = outcome.get("target_agent") or outcome.get("next") or "supervisor"
            if action == "retry":
                _emit(state, "retry", "supervisor",
                      f"节点失败，重试 {target}：{outcome.get('reason', '')}")
                return {**base, "next": target}
            if action == "skip":
                _emit(state, "skip", "supervisor",
                      f"跳过失败阶段，用已有信息继续：{outcome.get('reason', '')}")
                return {**base, "next": "write", "degraded": True}
            if action == "terminate":
                reason = str(outcome.get("reason") or "节点连续失败")
                _emit(state, "terminate", "supervisor", f"终止并定稿：{reason}")
                return {**base, "next": "finalize", "termination_reason": reason}

    # LLM 直接输出 retry / terminate 时的归一化兜底
    nxt = decision.next
    if nxt == "retry":
        last = errors[-1] if errors and isinstance(errors[-1], dict) else {}
        target = last.get("node")
        nxt = target if target in ("research", "write", "review", "revise") else "research"
    elif nxt == "terminate":
        return {"next": "finalize", "iterations": iterations + 1,
                "termination_reason": decision.reason or "调度请求终止"}
    return {"next": nxt, "iterations": iterations + 1}


async def revise_node(state: AgentState) -> dict:
    """返工：携带评审意见重新撰写（默认走轻量模型）。"""
    llm, model = make_role_llm("revise", temperature=0.1)
    prompt = (
        "根据评审意见修订下面的草稿，只依据证据，修复指出的问题后输出完整 Markdown 答案。\n\n"
        f"任务：{state['task']}\n\n【证据】\n{state['research']}\n\n"
        f"【原草稿】\n{state['draft']}\n\n【评审意见】\n{state['critique']}"
    )
    msg = await llm.ainvoke(prompt)
    draft = msg.content
    _track_cost(state, msg, prompt_chars=len(prompt), completion_chars=len(draft), model=model)
    _emit(state, "agent_end", "writer", f"返工完成（{len(draft)} 字）", model=model)
    return {"draft": draft, "messages": [{"role": "assistant", "content": draft}]}


async def finalize_node(state: AgentState) -> dict:
    """定稿：把通过评审的草稿作为最终答案输出。

    若本轮触发过死循环防护并生成了「部分结果」，则以 finalize_message(pr) 作为答案，
    明确「不输出未经验证的结论」，只汇总已收集事实、证据缺口与下一步。
    """
    partial = state.get("partial_object")
    if partial is None:
        answer = state.get("draft") or state.get("answer") or ""
    else:
        answer = _finalize_text(partial)
        _emit(state, "partial_result", "supervisor", answer,
              partial=state.get("partial_result") or {})
    reason = (state.get("termination_reason") or "").strip()
    if reason:
        answer = f"本次执行因 {reason} 提前终止，以下为已完成部分：\n\n{answer}"
    # 降级兜底：skip 后即使 writer 没遵守提示词，定稿也必须带「信息有限」标注
    if state.get("degraded") and "信息有限" not in answer:
        answer = (
            "> ⚠️ 信息有限：本次执行中有阶段失败被跳过，以下结论仅基于已有资料，"
            "缺失部分见「依据」与失败摘要。\n\n" + answer
        )
    _emit(state, "agent_end", "supervisor", f"定稿完成（{len(answer)} 字）", answer=answer)
    return {
        "answer": answer,
        "total_cost": float(state.get("total_cost") or 0.0),
        "cost_calls": int(state.get("cost_calls") or 0),
        "cost_breakdown": list(state.get("cost_breakdown") or []),
        "messages": [{"role": "assistant", "content": answer}],
    }


# --------------------------------------------------------------------------- #
# 人在回路（HITL）：LangGraph interrupt() + checkpointer 真挂起-恢复
# --------------------------------------------------------------------------- #
HITL_ACTIONS = ("proceed", "revise", "terminate")


def _hitl_available() -> bool:
    """langgraph.types.interrupt 是否可用（本机未装 langgraph 时为 False）。"""
    try:
        from langgraph.types import interrupt  # noqa: F401

        return True
    except Exception:  # noqa: BLE001 缺依赖 / 版本不兼容
        return False


def _human_interrupt(payload: dict) -> Any:
    """挂起图执行，等待人工决策；恢复时返回 Command(resume=...) 传入的值。

    注意：调用处不得包 try/except Exception——interrupt() 内部抛的 GraphInterrupt
    必须原样冒泡给 LangGraph 执行器，否则挂起会被当成节点异常吞掉。
    """
    from langgraph.types import interrupt

    return interrupt(payload)


def _build_hitl_payload(state: AgentState) -> dict:
    """构造挂起时给审批人 / 前端看的问题载荷。"""
    reasons = []
    signal = state.get("loop_signal")
    if signal:
        kind = signal.get("kind") if isinstance(signal, dict) else ""
        reasons.append(f"死循环防护触发（{kind}）")
    if state.get("degraded"):
        reasons.append("执行中有阶段失败被跳过，证据不完整")
    if state.get("termination_reason"):
        reasons.append(f"提前终止：{state['termination_reason']}")
    draft = (state.get("draft") or "").strip()
    partial = state.get("partial_result")
    return {
        "threadId": state.get("thread_id", ""),
        "task": state.get("task", ""),
        "reasons": reasons or ["结论未经评审通过"],
        "summary": "；".join(reasons) or "结论未经评审通过",
        "draftExcerpt": draft[:600],
        "partial": partial if isinstance(partial, dict) else None,
        "evidenceCount": len(state.get("evidence") or []),
        "round": int(state.get("hitl_rounds") or 0) + 1,
        "options": [
            {"action": "proceed", "label": "确认定稿", "desc": "按当前内容交付"},
            {"action": "revise", "label": "继续返工", "desc": "按备注意见再改一轮"},
            {"action": "terminate", "label": "终止", "desc": "不输出结论"},
        ],
    }


def _normalize_hitl_decision(raw: Any) -> dict:
    """归一人工决策：兼容 {"action":...} / 纯字符串 / None（fail-closed）。"""
    if isinstance(raw, dict):
        action = str(raw.get("action") or "").strip().lower()
        note = str(raw.get("note") or raw.get("reason") or "")
    elif isinstance(raw, str):
        action, note = raw.strip().lower(), ""
    else:
        action, note = "", ""
    if action not in HITL_ACTIONS:
        # 无有效输入 = 未确认：fail-closed，不交付未验证结论
        action, note = "terminate", note or "未收到有效人工决策，按终止处理"
    return {"action": action, "note": note}


def _needs_hitl(state: AgentState) -> bool:
    """是否需要人工闸门：开启 + 未超轮次 + 有可确认内容 + 结论未验证。"""
    if not state.get("hitl_enabled"):
        return False
    if int(state.get("hitl_rounds") or 0) >= int(HITL.get("max_rounds", 3)):
        return False
    if not _hitl_available():
        return False
    has_content = bool((state.get("draft") or "").strip()) or state.get("partial_object") is not None
    if not has_content:
        return False
    return bool(state.get("loop_signal")) or bool(state.get("degraded")) or bool(
        state.get("termination_reason")
    )


async def approval_node(state: AgentState) -> dict:
    """人工闸门：挂起图执行，等人工决策后续跑（真挂起-恢复，非重新发起请求）。

    不包 node_guard：interrupt() 抛的 GraphInterrupt 必须冒泡给执行器。
    """
    payload = _build_hitl_payload(state)
    _emit(state, "approval_required", "supervisor", payload["summary"], payload=payload)
    decision = _normalize_hitl_decision(_human_interrupt(payload))
    action = decision["action"]
    rounds = int(state.get("hitl_rounds") or 0) + 1
    history = list(state.get("hitl_history") or [])
    history.append({"round": rounds, "action": action, "note": decision["note"],
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    _emit(state, "approval_resolved", "supervisor", f"人工决策：{action}",
          action=action, round=rounds)
    base = {"hitl_rounds": rounds, "hitl_history": history,
            "hitl_decision": decision, "hitl_payload": payload}
    if action == "revise":
        note = decision["note"] or state.get("critique") or "按人工意见继续返工"
        return {**base, "next": "revise", "critique": note}
    if action == "terminate":
        return {**base, "next": "finalize", "termination_reason": "人工终止"}
    return {**base, "next": "finalize"}


def _route_after_approval(state: AgentState) -> str:
    """人工决策后的路由：返工（无草稿则先撰写）或定稿。"""
    if state.get("next") == "revise":
        return "revise" if (state.get("draft") or "").strip() else "write"
    return "finalize"


def _route_after_supervisor(state: AgentState) -> str:
    """Supervisor 决策后的条件路由（含返工次数上限，防止死循环烧 token）。"""
    # 死循环防护触发：结论未验证，落地前先转人工闸门；不可用时保持原定稿
    if state.get("loop_signal"):
        return "approval" if _needs_hitl(state) else "finalize"
    nxt = state.get("next") or "research"
    # terminate：终止并定稿
    if nxt == "terminate":
        return "finalize"
    # retry：回到失败节点重试（优先 target_agent，缺省回检索）
    if nxt == "retry":
        target = state.get("target_agent")
        return target if target in ("research", "write", "review", "revise") else "research"
    # 还没有草稿时不得进入评审/定稿，否则 finalize 会输出空答案
    if nxt in ("review", "finalize") and not (state.get("draft") or "").strip():
        return "write"
    # 降级 / 提前终止的结论落地前转人工闸门（未经评审通过，不得静默交付）
    if nxt == "finalize" and _needs_hitl(state):
        return "approval"
    if nxt == "revise" and state.get("iterations", 0) >= int(
        state.get("max_iterations") or DEFAULT_MAX_ITERATIONS
    ):
        return "finalize"
    return nxt if nxt in ("research", "write", "review", "revise", "finalize") else "research"


def _route_after_business_node(state: AgentState, default: str) -> str:
    """业务节点后的路由：节点异常（guard 置 next=supervisor）时回调度，否则走默认下一节点。"""
    if state.get("next") == "supervisor":
        return "supervisor"
    return default


def build_graph(index, checkpointer=None) -> Any:
    """构建多 Agent 协作状态图（每次请求重建，保证使用最新运行时配置）。

    research / write / review / revise 四个业务节点用 node_guard 包裹：异常时写入
    state.errors 并回到 supervisor，不崩整图（finalize 不包，保证必定产出答案）。

    checkpointer 非空时编译进图，支持按 thread_id 断点恢复；为 None 时保持原有行为。
    """
    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor_node)
    # enabled=false 时不包守卫（保持改造前的抛异常行为），便于排查"容错层是否吞了真实异常"
    wrap = (lambda name, fn: node_guard(name)(fn)) if AGENT_FAILURE.get(
        "enabled", True
    ) else (lambda name, fn: fn)
    builder.add_node("research", wrap("research", researcher_node))
    builder.add_node("write", wrap("write", writer_node))
    builder.add_node("review", wrap("review", reviewer_node))
    builder.add_node("revise", wrap("revise", revise_node))
    builder.add_node("finalize", finalize_node)
    # 人工闸门不包 node_guard：interrupt() 的 GraphInterrupt 必须冒泡给执行器
    builder.add_node("approval", approval_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {"research": "research", "write": "write", "review": "review",
         "revise": "revise", "finalize": "finalize", "approval": "approval"},
    )
    builder.add_conditional_edges(
        "approval",
        _route_after_approval,
        {"write": "write", "revise": "revise", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "research",
        lambda s: _route_after_business_node(s, "write"),
        {"write": "write", "supervisor": "supervisor"},
    )
    builder.add_conditional_edges(
        "write",
        lambda s: _route_after_business_node(s, "review"),
        {"review": "review", "supervisor": "supervisor"},
    )
    builder.add_conditional_edges(
        "review",
        lambda s: "supervisor",
        {"supervisor": "supervisor"},
    )
    builder.add_conditional_edges(
        "revise",
        lambda s: _route_after_business_node(s, "review"),
        {"review": "review", "supervisor": "supervisor"},
    )
    # 索引不入图：检索节点从 state["_index"] 读取调用方传入的实例
    return builder.compile(checkpointer=checkpointer)


GRAPH_SCHEMA = {
    "nodes": [
        {"id": "supervisor", "label": "调度 Agent", "desc": "任务解析 / 分发 / 终止决策"},
        {"id": "research", "label": "检索 Agent", "desc": "知识库 + 联网并行取证、聚合去重"},
        {"id": "write", "label": "撰写 Agent", "desc": "仅依据证据生成结构化草稿"},
        {"id": "review", "label": "评审 Agent", "desc": "事实核查、评分、给出返工意见"},
        {"id": "revise", "label": "返工", "desc": "携带评审意见重写，再交评审"},
        {"id": "approval", "label": "人工闸门", "desc": "未验证结论落地前挂起，等人工确认后续跑"},
        {"id": "finalize", "label": "定稿", "desc": "将通过评审的草稿输出为最终答案"},
    ],
    "edges": [
        {"from": "START", "to": "supervisor"},
        {"from": "supervisor", "to": "research", "when": "缺证据"},
        {"from": "supervisor", "to": "write", "when": "证据充分"},
        {"from": "supervisor", "to": "revise", "when": "评审未通过且未达上限"},
        {"from": "supervisor", "to": "approval", "when": "结论未验证（死循环/降级/提前终止）"},
        {"from": "supervisor", "to": "finalize", "when": "定稿"},
        {"from": "approval", "to": "revise", "when": "人工选择继续返工"},
        {"from": "approval", "to": "finalize", "when": "人工确认定稿 / 终止"},
        {"from": "finalize", "to": "END"},
        {"from": "research", "to": "write"},
        {"from": "write", "to": "review"},
        {"from": "review", "to": "supervisor"},
        {"from": "revise", "to": "review"},
    ],
}


# 触发 strict 档的任务意图与关键词：排查 / 诊断 / 定位类任务用更严阈值
STRICT_INTENTS = ("FAULT_DIAGNOSIS",)
STRICT_KEYWORDS = ("排查", "诊断", "定位")


def _normalize_profile(name: Any) -> str:
    """档位名归一：只认 default / strict，其它一律回退 default。"""
    return "strict" if str(name or "").strip().lower() == "strict" else "default"


def _resolve_profile(task: str = "", intent: str = "") -> str:
    """决定本轮使用的防护档位：strict 意图 / 关键词优先，否则用全局配置档位。"""
    if str(intent or "").strip().upper() in STRICT_INTENTS:
        return "strict"
    text = task or ""
    if any(k in text for k in STRICT_KEYWORDS):
        return "strict"
    return _normalize_profile(LOOP_GUARD_PROFILE)


def _profile_kwargs(profile: str) -> dict:
    """按档位取阈值：strict 读 LOOP_GUARD["strict"]，default 读 LOOP_GUARD 顶层键。"""
    if profile == "strict":
        strict = LOOP_GUARD.get("strict") or {}
        return {
            "max_steps": int(strict.get("max_steps", 8)),
            "max_same_tool": int(strict.get("max_same_tool", 3)),
            "max_same_args": int(strict.get("max_same_args", 2)),
            "timeout_s": float(strict.get("timeout_s", 45.0)),
            "max_output_chars": int(LOOP_GUARD.get("max_output_chars", 20000)),
        }
    return {
        "max_steps": int(LOOP_GUARD.get("max_steps", 12)),
        "max_same_tool": int(LOOP_GUARD.get("max_same_tool", 4)),
        "max_same_args": int(LOOP_GUARD.get("max_same_args", 3)),
        "timeout_s": float(LOOP_GUARD.get("timeout_s", 180.0)),
        "max_output_chars": int(LOOP_GUARD.get("max_output_chars", 20000)),
    }


def _make_guard(profile: str) -> LoopGuard:
    """按档位构造 LoopGuard；旧版（不识别 profile 参数）时退化为显式传阈值。"""
    kwargs = _profile_kwargs(profile)
    try:
        return LoopGuard(profile=profile, **kwargs)
    except TypeError:  # 兼容尚未支持 profile 的 LoopGuard
        return LoopGuard(**kwargs)


def _observe_guard(guard: Any, step: int, tool: str | None = None, args: Any = None,
                   output_text: str = "", ctx_chars: int = 0, error: Any = None):
    """统一 observe 入口：透传 error=（节点异常），旧版 observe 不识别时自动降级。"""
    if guard is None:
        return None
    try:
        return guard.observe(step, tool=tool, args=args, output_text=output_text,
                             ctx_chars=ctx_chars, error=error)
    except TypeError:
        return guard.observe(step, tool=tool, args=args, output_text=output_text,
                             ctx_chars=ctx_chars)


def _collect_facts(state: AgentState) -> list[str]:
    """已确认材料：优先取证据检索原文（evidence/research），不取未评审的草稿。"""
    research = (state.get("research") or "").strip()
    if research:
        return [ln.strip() for ln in research.splitlines() if ln.strip()][:20]
    return []


def _collect_evidence(state: AgentState) -> list[dict]:
    """证据：把检索证据包归一成 PartialResult 约定的 {type, source, content}。"""
    out: list[dict] = []
    for item in state.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        out.append({
            "type": str(item.get("kind") or ""),
            "source": str(item.get("source") or ""),
            "content": str(item.get("text") or ""),
        })
    return out


def _collect_timeline(state: AgentState, guard: Any) -> list[dict]:
    """时间线：优先用本轮协作事件队列，退化为防护器信号历史。"""
    rows = [
        {"at": r.get("ts"),
         "event": f"{r.get('agent') or ''} {r.get('type') or ''}：{str(r.get('text', ''))[:200]}"}
        for r in (_EVENT_SINK.get() or [])
    ]
    if rows:
        return rows
    try:
        snap = guard.snapshot()
    except Exception:  # noqa: BLE001 快照失败不影响部分结果
        return []
    return [{"at": s.get("ts"), "event": f"{s.get('kind')}: {s.get('detail')}"}
            for s in (snap.get("signals") or [])]


def _collect_missing(state: AgentState) -> list[str]:
    """证据缺口：按当前状态如实标注，不臆造结论。"""
    missing: list[str] = []
    if not (state.get("evidence") or []):
        missing.append("未检索到可用证据（知识库与联网均无命中）")
    draft = (state.get("draft") or "").strip()
    if not draft:
        missing.append("尚未形成可评审的草稿")
    elif not (state.get("critique") or "").strip():
        missing.append("草稿未通过评审核查")
    if not missing:
        missing.append("结论缺少可支撑的完整证据链")
    return missing


def _collect_next_steps(sig: Any) -> list[str]:
    """下一步建议：防护策略提示 + 通用收敛指引。"""
    steps: list[str] = []
    try:
        msg = recover_strategy(sig).get("message", "")
        if msg:
            steps.append(msg)
    except Exception:  # noqa: BLE001
        pass
    steps.append("缩小问题范围或补充关键参数（型号 / 报文 / 误差数据）后重试")
    steps.append("如需继续排查，请指明具体故障现象或标准号")
    return steps


def _build_partial(state: AgentState, guard: Any, sig: Any) -> Any:
    """critical 触发时生成部分结果；防护器/模块不支持时返回 None（不硬编答案）。"""
    builder = getattr(guard, "build_partial", None)
    if builder is None:
        return None
    try:
        return builder(
            facts=_collect_facts(state),
            evidence=_collect_evidence(state),
            timeline=_collect_timeline(state, guard),
            unconfirmed=[state["critique"]] if (state.get("critique") or "").strip() else [],
            missing_evidence=_collect_missing(state),
            next_steps=_collect_next_steps(sig),
        )
    except Exception:  # noqa: BLE001 部分结果生成失败不应影响定稿
        return None


def _finalize_text(partial: Any) -> str:
    """用 finalize_message 渲染部分结果文本；函数缺失时退化为 to_markdown。"""
    try:
        from ..partial_result import finalize_message

        return finalize_message(partial)
    except Exception:  # noqa: BLE001
        try:
            return partial.to_markdown()
        except Exception:  # noqa: BLE001
            return "本轮未形成可验证的最终结论（已触发死循环防护），请补充关键信息后重试。"


def _build_loop_guard(task: str = "", intent: str = "") -> LoopGuard | None:
    """按配置构建死循环防护器；关闭时返回 None（保持旧行为）。

    排查 / 诊断 / 定位类任务（intent=FAULT_DIAGNOSIS 或任务含关键词）走 strict 档，
    其余走 LOOP_GUARD_PROFILE 指定的档位（默认 default，阈值与改造前一致）。
    """
    if not LOOP_GUARD.get("enabled", True):
        return None
    guard = _make_guard(_resolve_profile(task, intent))
    guard.start()
    return guard


def build_runtime_resources(task: str, intent: str, index, worker: Any = None) -> dict:
    """构造不可序列化的运行时资源，供恢复执行时通过 Command(update=...) 重新注入。

    checkpointer 落盘时会把这些键剥离为 None（见 memory/runtime.py 的 ResourceSafeSerde），
    恢复时必须重新注入，否则检索节点拿不到索引、调度节点拿不到死循环守卫。
    """
    res: dict = {
        "_index": index,
        "loop_guard": _build_loop_guard(task, intent),
        "retry_policy": RetryPolicy(AGENT_FAILURE["max_retries"]),
        "cost_tracker": CostTracker(AGENT_FAILURE["cost_limit"]),
    }
    if worker is not None:
        res["research_worker"] = worker
    return res


def new_run_state(task: str, mode: str, thread_id: str, index,
                  intent: str = "") -> AgentState:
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
        "research_worker": None,
        "loop_guard": _build_loop_guard(task, intent),
        "loop_signal": None,
        "intent": intent,
        "partial_result": None,
        "partial_object": None,
        # —— 三层错误处理（纯加法）——
        "errors": [],
        "retry_policy": RetryPolicy(AGENT_FAILURE["max_retries"]),
        "cost_tracker": CostTracker(AGENT_FAILURE["cost_limit"]),
        "max_iterations": AGENT_FAILURE["max_iterations"],
        "handled_errors": 0,
        "termination_reason": "",
        "failure_summary": "",
        "degraded": False,
        # —— 成本控制 ——
        "total_cost": 0.0,
        "cost_calls": 0,
        "cost_breakdown": [],
        "cost_ledger": CostLedger(),
        # —— 人在回路（HITL）——
        "hitl_enabled": bool(HITL.get("enabled", True)),
        "hitl_rounds": 0,
        "hitl_payload": None,
        "hitl_decision": None,
        "hitl_history": [],
    }
