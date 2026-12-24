"""Agent 行为评测目标与数据集：真实 Agent（在线）/ 脚本化 Agent（离线）/ agent_golden_v1。

导入本模块即向 meter_kb.harness.registry 自动注册：
  · 目标 `agent`           AgentTarget          真实调用 meter_kb.agent（LangGraph 单 Agent），
                                                导入失败回退 meter_kb.multiagent；失败统一返回 error
  · 目标 `agent-scripted`  ScriptedAgentTarget  按 sample.metadata 的 scripted_* 字段构造轨迹，
                                                不调用 LLM，用于无额度时跑通评测链路
  · 数据集 `agent_golden_v1`  load_agent_golden_v1  读取 data/eval/datasets/agent_golden_v1.v1.0.json

重型依赖（langchain / llama_index / Milvus 索引）全部延迟导入，导入本模块不会触发。
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from meter_kb.harness.registry import registry
from meter_kb.harness.types import HarnessSample, TargetOutput

__all__ = [
    "AgentTarget",
    "ScriptedAgentTarget",
    "load_agent_golden_v1",
]

_REPO_ROOT = Path(__file__).resolve().parents[2]
AGENT_GOLDEN_V1_FILE = "agent_golden_v1.v1.0.json"


def _resolve_dataset_path(filename: str = AGENT_GOLDEN_V1_FILE) -> Path:
    """在仓库根 / cwd / 容器布局等候选目录中定位数据集文件。"""
    fname = Path(filename)
    if fname.is_absolute() and fname.exists():
        return fname
    candidates: list[Path] = []
    env_dir = os.environ.get("EVAL_DATASET_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend(
        [
            Path("data/eval/datasets"),
            _REPO_ROOT / "data/eval/datasets",
            Path("/app/data/eval/datasets"),
            Path("/app/ai-service/data/eval/datasets"),
        ]
    )
    for directory in candidates:
        candidate = directory / filename
        if candidate.exists() and candidate.is_file():
            return candidate
    raise FileNotFoundError(f"未找到 Agent 评测数据集 {filename}；已尝试：{candidates}")


# --------------------------------------------------------------------------- #
# 容错取值辅助
# --------------------------------------------------------------------------- #
def _field(obj: Any, name: str, default: Any = None) -> Any:
    """兼容对象属性与 dict 两种形态的安全取值。"""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _metadata(obj: Any) -> dict:
    meta = _field(obj, "metadata")
    return meta if isinstance(meta, dict) else {}


def _as_number(value: Any, default: float) -> float:
    if value is None or isinstance(value, bool):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _make_output(
    *,
    answer: str = "",
    tool_calls: list[dict[str, Any]] | None = None,
    tokens: int = 0,
    cost: float = 0.0,
    latency_ms: float = 0.0,
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> TargetOutput:
    return TargetOutput(
        answer=answer or "",
        contexts=[],
        ranked_docs=[],
        tool_calls=list(tool_calls or []),
        tokens=int(tokens or 0),
        cost=float(cost or 0.0),
        latency_ms=float(latency_ms or 0.0),
        error=error,
        extra=dict(extra or {}),
    )


def _usage_tokens(msg: Any) -> int:
    """从流式消息里取本次 LLM 调用的总 token（兼容 usage_metadata / response_metadata）。"""
    try:
        usage = getattr(msg, "usage_metadata", None)
        total = usage.get("total_tokens") if isinstance(usage, dict) else None
        if total is None:
            meta = getattr(msg, "response_metadata", None)
            if isinstance(meta, dict):
                tu = meta.get("token_usage") or meta.get("usage") or {}
                if isinstance(tu, dict):
                    total = tu.get("total_tokens")
        return int(total or 0)
    except (TypeError, ValueError):
        return 0


def _tool_result_ok(msg: Any) -> bool:
    """工具结果是否成功：ToolMessage.status=error 或返回被动作校验拦截都算失败。"""
    if getattr(msg, "status", None) == "error":
        return False
    text = getattr(msg, "content", "")
    if not isinstance(text, str):
        text = str(text or "")
    stripped = text.strip()
    if stripped.startswith("[动作被拦截]") or stripped.startswith("[拦截]"):
        return False
    return True


def _normalize_call(call: Any) -> dict[str, Any]:
    if isinstance(call, dict):
        name = call.get("name")
        ok = call.get("ok", True)
        latency = call.get("latency_ms", 50)
    else:
        name = getattr(call, "name", None)
        ok = getattr(call, "ok", True)
        latency = getattr(call, "latency_ms", 50)
    return {
        "name": str(name or ""),
        "ok": bool(ok),
        "latency_ms": _as_number(latency, 50.0),
    }


# --------------------------------------------------------------------------- #
# 真实 Agent 目标
# --------------------------------------------------------------------------- #
class AgentTarget:
    """真实 Agent 目标：调用 meter_kb.agent（LangGraph 单 Agent）执行问答。

    参数（均可用 kwargs 透传，允许 llm=None）：
      llm             自定义 LLM（默认走 meter_kb.llm.make_chat_llm）；
      index           预建检索索引（默认懒加载 create_or_load_index）；
      mode            fast / deep；
      skill           强制加载的技能对象（可选）；
      mcp_tools       MCP 远程工具列表（可选）；
      thread_id       会话 id（默认按样本 id 隔离）；
      recursion_limit LangGraph 步数上限；
      backend         auto（默认，单 Agent 失败回退 multiagent）/ agent / multiagent。

    执行失败（导入失败、LLM 402、索引不可用等）不抛异常，
    统一返回 TargetOutput(error=..., answer="")，并尽量带上已发生的 tool_calls / latency / tokens。
    """

    def __init__(
        self,
        llm: Any = None,
        index: Any = None,
        mode: str = "fast",
        skill: Any = None,
        mcp_tools: list | None = None,
        thread_id: str | None = None,
        recursion_limit: int | None = None,
        backend: str = "auto",
        **kwargs: Any,
    ) -> None:
        self.llm = llm
        self.index = index
        self.mode = mode or "fast"
        self.skill = skill
        self.mcp_tools = mcp_tools
        self.thread_id = thread_id
        self.recursion_limit = recursion_limit
        self.backend = backend or "auto"
        self.kwargs = kwargs
        self._agent = None
        self._lock = threading.RLock()

    # ---------------------------- 对外入口 ---------------------------- #
    def run(self, sample: Any) -> TargetOutput:
        started = time.perf_counter()
        trace: dict[str, Any] = {"tool_calls": [], "tokens": 0, "backend": None}
        try:
            answer = self._execute(sample, trace)
            elapsed = (time.perf_counter() - started) * 1000
            tokens = int(trace.get("tokens") or 0)
            return _make_output(
                answer=answer,
                tool_calls=trace.get("tool_calls") or [],
                tokens=tokens,
                cost=self._estimate_cost(tokens),
                latency_ms=round(elapsed, 2),
                error=None,
                extra=self._extra(trace),
            )
        except Exception as exc:  # noqa: BLE001 评测目标不允许把异常抛给 runner
            elapsed = (time.perf_counter() - started) * 1000
            return _make_output(
                answer="",
                tool_calls=trace.get("tool_calls") or [],
                tokens=int(trace.get("tokens") or 0),
                cost=0.0,
                latency_ms=round(elapsed, 2),
                error=f"{type(exc).__name__}: {exc}",
                extra=self._extra(trace),
            )

    def _extra(self, trace: dict[str, Any]) -> dict[str, Any]:
        extra: dict[str, Any] = {"mode": self.mode}
        for key in ("backend", "fallback", "events"):
            if trace.get(key) is not None:
                extra[key] = trace[key]
        return extra

    @staticmethod
    def _estimate_cost(tokens: int) -> float:
        if not tokens:
            return 0.0
        try:
            from meter_kb.config import MODEL
            from meter_kb.cost import estimate_cost

            return round(estimate_cost(MODEL, tokens, 0), 8)
        except Exception:  # noqa: BLE001 成本核算失败不影响评测
            return 0.0

    # ---------------------------- 执行编排 ---------------------------- #
    def _execute(self, sample: Any, trace: dict[str, Any]) -> str:
        question = str(_field(sample, "question") or "")
        if self.backend == "multiagent":
            return self._run_multiagent(sample, question, trace)
        if self.backend == "agent":
            return self._stream_agent(self._get_agent(), sample, question, trace)
        # auto：优先单 Agent，导入期失败（缺 langchain 等）回退多 Agent 协作
        try:
            agent = self._get_agent()
        except ImportError as exc:
            trace["fallback"] = f"{type(exc).__name__}: {exc}"
            return self._run_multiagent(sample, question, trace)
        return self._stream_agent(agent, sample, question, trace)

    def _ensure_index(self):
        if self.index is not None:
            return self.index
        with self._lock:
            if self.index is not None:
                return self.index
            from meter_kb.index import create_or_load_index
            from meter_kb.llm import setup_embed, setup_llm

            setup_llm()
            setup_embed()
            self.index = create_or_load_index()
        return self.index

    def _get_agent(self):
        if self._agent is not None:
            return self._agent
        with self._lock:
            if self._agent is not None:
                return self._agent
            index = self._ensure_index()
            from meter_kb import agent as agent_mod

            build_agent = getattr(agent_mod, "build_agent")
            build_kwargs: dict[str, Any] = {
                "mode": self.mode,
                "skill": self.skill,
                "mcp_tools": self.mcp_tools,
            }
            if self.kwargs.get("checkpointer") is not None:
                build_kwargs["checkpointer"] = self.kwargs["checkpointer"]
            original_make_llm = None
            if self.llm is not None:
                # build_agent 内部固定走 make_chat_llm()，注入自定义 LLM 时临时替换
                original_make_llm = getattr(agent_mod, "make_chat_llm", None)
                agent_mod.make_chat_llm = lambda *a, **k: self.llm
            try:
                self._agent = build_agent(index, **build_kwargs)
            finally:
                if original_make_llm is not None:
                    agent_mod.make_chat_llm = original_make_llm
        return self._agent

    def _thread_id(self, sample: Any) -> str:
        if self.thread_id:
            return str(self.thread_id)
        sid = _field(sample, "id") or "sample"
        return f"harness-{sid}"

    # ---------------------------- 单 Agent 流式执行 ---------------------------- #
    def _stream_agent(self, agent, sample: Any, question: str, trace: dict[str, Any]) -> str:
        from langchain_core.messages import AIMessageChunk, ToolMessage

        metadata = _metadata(sample)
        domain = str(metadata.get("domain") or "in")
        config: dict[str, Any] = {
            "configurable": {"thread_id": self._thread_id(sample), "domain": domain}
        }
        if self.recursion_limit:
            config["recursion_limit"] = int(self.recursion_limit)

        answer_parts: list[str] = []
        # 调用序号 → {name, started}：模型的工具调用分片按 index 累积，ToolMessage 到达时配对结算
        pending: dict[int, dict[str, Any]] = {}
        usage_by_msg: dict[str, int] = {}
        anon_tokens = 0

        def _flush_pending(ok: bool) -> None:
            for idx in sorted(pending):
                item = pending[idx]
                name = item.get("name")
                if not name:
                    continue
                elapsed = max(time.perf_counter() - item["started"], 0.0) * 1000
                trace["tool_calls"].append(
                    {"name": name, "ok": ok, "latency_ms": round(elapsed, 2)}
                )
            pending.clear()

        try:
            for chunk in agent.stream(
                {"messages": [("user", question)]},
                config=config,
                stream_mode="messages",
            ):
                msg = chunk[0] if isinstance(chunk, (list, tuple)) else chunk
                total = _usage_tokens(msg)
                if total:
                    mid = getattr(msg, "id", None)
                    if mid:
                        if total > usage_by_msg.get(mid, 0):
                            usage_by_msg[mid] = total
                    elif not getattr(msg, "content", None):
                        anon_tokens += total

                tool_chunks = getattr(msg, "tool_call_chunks", None)
                if tool_chunks:
                    for tc in tool_chunks:
                        index = (
                            tc.get("index", 0)
                            if isinstance(tc, dict)
                            else getattr(tc, "index", 0)
                        )
                        if index is None:
                            index = 0
                        item = pending.setdefault(
                            index, {"name": None, "started": time.perf_counter()}
                        )
                        name = (
                            tc.get("name")
                            if isinstance(tc, dict)
                            else getattr(tc, "name", None)
                        )
                        if name and not item["name"]:
                            item["name"] = name
                    continue

                if isinstance(msg, ToolMessage):
                    result_name = getattr(msg, "name", None)
                    call = None
                    if pending:
                        key = min(pending)
                        if result_name:
                            for k in sorted(pending):
                                if pending[k].get("name") == result_name:
                                    key = k
                                    break
                        call = pending.pop(key)
                    if call is None:
                        call = {"name": result_name or "unknown", "started": time.perf_counter()}
                    elapsed = max(time.perf_counter() - call["started"], 0.0) * 1000
                    trace["tool_calls"].append(
                        {
                            "name": call.get("name") or result_name or "unknown",
                            "ok": _tool_result_ok(msg),
                            "latency_ms": round(elapsed, 2),
                        }
                    )
                    continue

                if isinstance(msg, AIMessageChunk):
                    content = getattr(msg, "content", None)
                    if isinstance(content, str) and content:
                        answer_parts.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict) and part.get("text"):
                                answer_parts.append(str(part["text"]))
        except Exception:
            # 异常中断：已发起但未拿到结果的工具调用记为失败，保留现场供上层生成 error 输出
            _flush_pending(ok=False)
            trace["tokens"] = sum(usage_by_msg.values()) + anon_tokens
            raise

        # 正常结束仍挂起的调用（结果被合并 / 未回传）按已发起成功计
        _flush_pending(ok=True)
        trace["tokens"] = sum(usage_by_msg.values()) + anon_tokens
        trace["backend"] = "agent"
        return "".join(answer_parts).strip()

    # ---------------------------- 多 Agent 回退 ---------------------------- #
    def _run_multiagent(self, sample: Any, question: str, trace: dict[str, Any]) -> str:
        index = self._ensure_index()
        from meter_kb.multiagent import build_graph, new_run_state, set_event_sink

        graph = build_graph(index)
        events: list = []
        set_event_sink(events)
        try:
            state = graph.invoke(
                new_run_state(question, self.mode, self._thread_id(sample), index)
            )
        finally:
            set_event_sink(None)
        trace["backend"] = "multiagent"
        trace["events"] = len(events)
        if isinstance(state, dict):
            answer = state.get("answer") or state.get("draft") or ""
        else:
            answer = getattr(state, "answer", "") or ""
        return str(answer).strip()


# --------------------------------------------------------------------------- #
# 脚本化 Agent 目标（离线演示 / 测试）
# --------------------------------------------------------------------------- #
class ScriptedAgentTarget:
    """离线演示 / 测试用 Agent：不调用 LLM，按 sample.metadata 的 scripted_* 字段构造轨迹。

    读取字段：scripted_tool_calls（[{name, ok, latency_ms}]）、scripted_answer、
    scripted_latency_ms、scripted_tokens（可选 scripted_cost）。
    缺失时用期望工具构造一条成功轨迹：
      tool_calls = [{name: t, ok: True, latency_ms: 50} for t in expected_tools]
      answer = expected_answer，latency_ms = 200，tokens = 300。
    """

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    def run(self, sample: Any) -> TargetOutput:
        meta = _metadata(sample)
        expected_tools = [str(t) for t in (meta.get("expected_tools") or []) if t]

        raw_calls = meta.get("scripted_tool_calls")
        if isinstance(raw_calls, (list, tuple)):
            tool_calls = [
                _normalize_call(c) for c in raw_calls if c is not None
            ]
        else:
            tool_calls = [
                {"name": t, "ok": True, "latency_ms": 50.0} for t in expected_tools
            ]

        answer = meta.get("scripted_answer")
        if answer is None:
            answer = _field(sample, "expected_answer") or ""
        latency_ms = _as_number(meta.get("scripted_latency_ms"), 200.0)
        tokens = int(_as_number(meta.get("scripted_tokens"), 300))
        cost = _as_number(meta.get("scripted_cost"), 0.0)

        return _make_output(
            answer=str(answer),
            tool_calls=tool_calls,
            tokens=tokens,
            cost=cost,
            latency_ms=latency_ms,
            error=None,
            extra={"scripted": True},
        )


# --------------------------------------------------------------------------- #
# 数据集 loader：agent_golden_v1
# --------------------------------------------------------------------------- #
def load_agent_golden_v1(
    path: str | Path | None = None, **kwargs: Any
) -> list[HarnessSample]:
    """读取 agent_golden_v1 数据集，转 HarnessSample（expectedTools → metadata.expected_tools）。"""
    file_path = Path(path) if path else _resolve_dataset_path()
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    cases = data.get("cases") if isinstance(data, dict) else data
    samples: list[HarnessSample] = []
    for i, case in enumerate(cases or []):
        if not isinstance(case, dict):
            continue
        expected_tools = [str(t) for t in (case.get("expectedTools") or []) if t]
        metadata: dict[str, Any] = {
            "expected_tools": expected_tools,
            # 域外问题（含 web_search）才允许联网，其余强制走知识库
            "domain": "out" if "web_search" in expected_tools else "in",
            "source": "agent_golden_v1",
        }
        samples.append(
            HarnessSample(
                id=str(case.get("id") or f"a{i + 1:02d}"),
                question=str(case.get("question") or ""),
                expected_answer=str(case.get("expectedAnswer") or ""),
                expected_docs=list(case.get("expectedDocs") or []),
                group=str(case.get("group") or ""),
                tags=list(case.get("tags") or []),
                difficulty=str(case.get("difficulty") or "normal"),
                metadata=metadata,
            )
        )
    return samples


# --------------------------------------------------------------------------- #
# 注册（导入即注册）
# --------------------------------------------------------------------------- #
registry.register_target(
    "agent",
    AgentTarget,
    "真实 Agent：调用 meter_kb.agent（LangGraph 单 Agent）执行问答，导入失败回退 multiagent；失败返回 error，支持 llm=None 等 kwargs",
)
registry.register_target(
    "agent-scripted",
    ScriptedAgentTarget,
    "脚本化 Agent（离线演示/测试）：按 sample.metadata 的 scripted_* 字段构造轨迹，不调用 LLM",
)
registry.register_dataset(
    "agent_golden_v1",
    load_agent_golden_v1,
    "Agent 行为评测集 v1：16 条覆盖知识检索/故障案例/协议解析/误差计算/技能/文件对比/选型推荐/联网的工具调用用例",
)
