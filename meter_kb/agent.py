"""Agent 编排入口：组装 LLM / 检索器 / 工具组 / 记忆 checkpointer。

工具实现与动作校验在 tools.py（新增工具按组归位），域判定在 domain.py。
对外保持兼容，以下导入路径均有效：
    from meter_kb.agent import build_agent, validate_action, is_meter_domain, TOOL_WHITELIST
"""

import json
from typing import Any

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from .config import AGENT_BACKEND, SYSTEM_PROMPT
from .domain import is_meter_domain
from .llm import make_chat_llm
from .loop_guard import LoopGuard, LoopSignal, alert, recover_strategy
from .retriever import build_retriever
from .tools import (
    TOOL_WHITELIST,
    make_calc_tools,
    make_protocol_tools,
    make_retrieval_tools,
    make_skill_tools,
    make_web_tools,
    validate_action,
)

__all__ = [
    "TOOL_WHITELIST",
    "GuardedAgent",
    "build_agent",
    "build_toolset",
    "is_meter_domain",
    "run_with_guard",
    "validate_action",
]


def build_toolset(index, mode: str = "fast", skill=None, mcp_tools=None):
    """构建当前模式工具集；传入技能时按 allowed_tools 做硬隔离（只绑定允许的工具）。

    mcp_tools：MCP Server 提供的远程工具（LangChain Tool）。与本地协议 / 计算工具
    同名时按名替换，使规则能力走独立 MCP 进程（跨进程复用）；未接入 MCP 时自动
    回退本地 @tool，工具名与语义完全一致。
    """
    retriever = build_retriever(index, mode)
    mcp_by_name = {getattr(t, "name", ""): t for t in (mcp_tools or [])}
    protocol_calc = [
        mcp_by_name.get(t.name, t) for t in (*make_protocol_tools(), *make_calc_tools())
    ]
    tools = [
        *make_retrieval_tools(retriever, mode),
        *protocol_calc,
        *make_skill_tools(),
        *make_web_tools(),
    ]
    if skill is not None:
        allowed = set(skill.allowed_tools or [])
        tools = [t for t in tools if getattr(t, "name", "") in allowed]
    return tools


def build_agent(
    index,
    mode: str = "fast",
    checkpointer=None,
    skill=None,
    mcp_tools=None,
    loop_guard: LoopGuard | None = None,
    timeout_s: float | None = None,
):
    """按模式构建可直接 invoke/stream 的 LangGraph agent。

    传入 skill 时强制加载该技能规范，并只绑定技能 allowed_tools 中的工具，
    从运行时结构上隔离越权工具调用（不是仅靠提示词软约束）。
    传入 loop_guard 时把死循环防护器挂到 agent 上（agent.loop_guard），
    调用方不传时行为与改造前完全一致。
    """
    llm = make_chat_llm()
    if checkpointer is None:
        checkpointer = InMemorySaver()
    tools = build_toolset(index, mode=mode, skill=skill, mcp_tools=mcp_tools)
    system_prompt = SYSTEM_PROMPT
    if skill is not None:
        from .skills.runtime import instruction_text

        allowed_names = ", ".join(sorted({t.name for t in tools}))
        system_prompt += (
            f"\n\n【已强制加载企业技能：{skill.name}（{skill.id} v{skill.version}）】\n"
            + instruction_text(skill.id)
            + "\n本技能已加载，无需再调用 list_skills / load_skill。"
            + f"本技能仅允许使用以下工具：{allowed_names}；禁止调用其他业务工具。"
        )
    if AGENT_BACKEND == "deep":
        # LangChain Deep Agents：在 ReAct 之上内置规划待办、文件读写/编辑、Shell、子代理等工具，
        # 更适合多步、长链路的企业知识任务（配置中心可切回 react）。
        from deepagents import create_deep_agent

        agent = create_deep_agent(
            llm,
            tools=tools,
            system_prompt=system_prompt,
            checkpointer=checkpointer,
        )
    else:
        agent = create_agent(
            llm,
            tools=tools,
            system_prompt=system_prompt,
            checkpointer=checkpointer,
        )
    return _attach_loop_guard(agent, loop_guard, timeout_s)


class GuardedAgent:
    """轻量代理：把 loop_guard 挂到 agent 上，其余属性/方法原样透传。

    仅在目标 agent 不支持动态属性时启用（正常路径直接 setattr）。
    """

    def __init__(self, agent, guard: LoopGuard, timeout_s: float | None = None):
        object.__setattr__(self, "_agent", agent)
        object.__setattr__(self, "loop_guard", guard)
        object.__setattr__(self, "loop_timeout_s", timeout_s)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_agent"), name)


def _attach_loop_guard(agent, guard: LoopGuard | None, timeout_s: float | None = None):
    """把 LoopGuard 挂到 agent 上；不传 guard 时原样返回（保持旧行为）。"""
    if guard is None or agent is None:
        return agent
    if timeout_s is not None:
        try:
            guard.timeout_s = float(timeout_s)
        except Exception:  # noqa: BLE001 覆盖失败不影响挂载
            pass
    try:
        setattr(agent, "loop_guard", guard)
        return agent
    except Exception:  # noqa: BLE001 Pydantic 等禁止额外属性时用代理包装
        return GuardedAgent(agent, guard, timeout_s)


def run_with_guard(agent, messages, guard: LoopGuard | None = None, **kwargs) -> dict:
    """在 LoopGuard 保护下运行 agent，逐步检测死循环并按恢复策略处理。

    逐步消费 agent 的 messages 流：工具调用 / 工具结果 / 回答增量都做一次 observe；
    命中 critical 信号时按 recover_strategy 收尾（finalize 保留已有答案 / reset_context
    重置计数 / abort 中止），避免无限消耗。返回::

        {"answer": str, "aborted": bool, "signal": dict | None, "steps": int}
    """
    guard = guard or LoopGuard()
    guard.start()

    from langchain_core.messages import ToolMessage

    answer_parts: list[str] = []
    pending: dict[int, dict] = {}
    steps = 0
    signal: LoopSignal | None = None
    aborted = False
    tool_seen: list[str] = []
    errors_seen: list[str] = []
    partial: dict | None = None

    def _ctx_chars() -> int:
        return sum(len(p) for p in answer_parts)

    def _parse_args(raw: str) -> Any:
        """把流式拼接出来的参数字符串还原成 dict，保证 sort_keys 去重生效。"""
        text = (raw or "").strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, (dict, list)) else {"value": parsed}
        except Exception:  # noqa: BLE001 非法 JSON 时退化为原文
            return {"raw": text}

    def _handle(sig: LoopSignal) -> None:
        nonlocal signal, aborted, partial
        signal = sig
        decision = recover_strategy(sig)
        action = decision["action"]
        alert(sig, ctx_info={"scene": "run_with_guard"})
        if guard.should_abort(sig):
            if action == "reset_context":
                guard.reset()
            else:
                # 带部分结果定稿：不硬编答案，把已查到的东西交出去
                try:
                    pr = guard.build_partial(
                        facts=answer_parts[-1:] if answer_parts else [],
                        evidence=[
                            {"type": "tool", "source": t, "content": t, "at": ""}
                            for t in tool_seen[-5:]
                        ],
                        unconfirmed=[],
                        missing_evidence=[f"因 {sig.kind} 中断，后续步骤未完成"],
                        next_steps=[decision.get("message", "人工接手继续排查")],
                    )
                    partial = pr.to_dict()
                except Exception:  # noqa: BLE001 部分结果失败不影响收尾
                    partial = None
            aborted = True

    def _flush() -> None:
        nonlocal steps
        for idx in sorted(pending):
            if aborted:
                break
            item = pending[idx]
            name = item["name"]
            if not name:
                continue
            steps += 1
            sig = guard.observe(
                steps,
                tool=name,
                args=_parse_args("".join(item["parts"])),
                ctx_chars=_ctx_chars(),
            )
            if sig is not None:
                _handle(sig)
            elif name:
                tool_seen.append(name)
        pending.clear()

    try:
        for chunk in agent.stream(
            {"messages": messages}, stream_mode="messages", **kwargs
        ):
            msg = chunk[0] if isinstance(chunk, (list, tuple)) else chunk

            if getattr(msg, "tool_call_chunks", None):
                for tc in msg.tool_call_chunks:
                    index = (
                        tc.get("index", 0)
                        if isinstance(tc, dict)
                        else getattr(tc, "index", 0)
                    )
                    if index is None:
                        index = 0
                    item = pending.setdefault(index, {"name": None, "parts": []})
                    name = _tool_name(tc)
                    if name and not item["name"]:
                        item["name"] = name
                    args = (
                        tc.get("args")
                        if isinstance(tc, dict)
                        else getattr(tc, "args", None)
                    )
                    if args:
                        item["parts"].append(
                            args
                            if isinstance(args, str)
                            else json.dumps(args, ensure_ascii=False)
                        )
            elif isinstance(msg, ToolMessage) and msg.content:
                _flush()
                if aborted:
                    break
                steps += 1
                sig = guard.observe(
                    steps,
                    output_text=str(msg.content)[:500],
                    ctx_chars=_ctx_chars() + len(str(msg.content)),
                )
                if sig is not None:
                    _handle(sig)
            elif getattr(msg, "content", None) and not isinstance(msg, ToolMessage):
                _flush()
                if aborted:
                    break
                if isinstance(msg.content, str):
                    answer_parts.append(msg.content)
                sig = guard.observe(
                    max(steps, 1), output_text=str(msg.content), ctx_chars=_ctx_chars()
                )
                if sig is not None:
                    _handle(sig)
            if aborted:
                break
        else:
            _flush()
    except Exception as exc:  # noqa: BLE001 运行异常不抛出，作为中止返回
        aborted = True
        if signal is None:
            signal = LoopSignal(
                kind="timeout", detail=f"运行异常：{exc}", step=steps, severity="critical"
            )
            alert(signal, ctx_info={"scene": "run_with_guard"})

    return {
        "answer": "".join(answer_parts),
        "aborted": aborted,
        "signal": signal.to_dict() if signal is not None else None,
        "steps": steps,
        "partial_result": partial,
    }


def _tool_name(tool_chunk) -> str | None:
    """tool_call_chunk 兼容 dict / 对象两种形态。"""
    if isinstance(tool_chunk, dict):
        return tool_chunk.get("name")
    return getattr(tool_chunk, "name", None)
