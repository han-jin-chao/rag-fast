"""Agent 流式翻译：把 LangGraph 消息流翻译成思维链事件（工具名/入参/步序/返回预览）。

传输层逻辑，与 routers/chat.py 的 SSE 协议配套；分流决策见 services/routing.py。
"""

import json

from langchain_core.messages import AIMessageChunk, ToolMessage

from app_state import state
from meter_kb.config import AGENT_RECURSION_LIMIT
from meter_kb.skills import Principal
from meter_kb.skills.access import identity_config
from meter_kb.tools import validate_action
from schemas import ChatRequest

TOOL_PREVIEW_LEN = 200  # 工具返回预览长度，避免把整段检索原文推给前端
TOOL_ARGS_LEN = 300  # 工具入参在事件里的最大长度


def _tool_name(tool_chunk) -> str | None:
    """tool_call_chunk 兼容 dict / 对象两种形态（与 meter_kb.cli 一致）。"""
    if isinstance(tool_chunk, dict):
        return tool_chunk.get("name")
    return getattr(tool_chunk, "name", None)


def _tool_args(args) -> str:
    """工具入参摘要：分片累积后再拼接，避免只拿到半截 JSON。"""
    text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return " ".join(text.split())[:TOOL_ARGS_LEN]


def agent_events(
    req: ChatRequest,
    mode: str,
    answer_parts: list[str],
    domain_out: bool,
    skill=None,
):
    """Agent 流式：输出思维链事件（工具名 / 入参 / 步序 / 返回预览）。

    模型的工具调用是分片下发的，这里按调用序号把同一调用的入参累积完整后再发事件，
    否则前端轨迹里只能看到半截参数。传入 skill 时使用工具白名单隔离后的技能 Agent。
    """
    agent = state.skill_agent(mode, skill) if skill is not None else state.agents[mode]
    configurable = {
        # 域标记随 config 传给工具：域内问题即使调用 web_search 也会被拦截
        "thread_id": req.thread_id,
        "domain": "out" if domain_out else "in",
    }
    configurable.update(
        identity_config(
            Principal(
                user_id=req.user_id,
                username=req.username,
                role=req.role,
                department=req.department,
            )
        )
    )
    if skill is not None:
        configurable["skill_id"] = skill.id
        configurable["allowed_tools"] = list(skill.allowed_tools or [])
    config = {
        "configurable": configurable,
        # 步数硬上限：工具被反复调用 / 死循环时直接终止，避免无限消耗
        "recursion_limit": AGENT_RECURSION_LIMIT,
    }
    # key=调用序号 → {name, parts}；收到工具结果或纯文本回复时统一 flush
    pending: dict[int, dict] = {}
    step = 0

    def flush():
        nonlocal step
        for idx in sorted(pending):
            item = pending[idx]
            name = item["name"]
            if not name:
                continue
            step += 1
            raw_args = "".join(item["parts"])
            try:
                args_obj = json.loads(raw_args) if raw_args.strip() else {}
            except Exception:
                args_obj = {}
            ok, reason = validate_action(name, args_obj)
            if ok and skill is not None and name not in (skill.allowed_tools or []):
                ok, reason = False, f"工具 {name} 不在技能 {skill.id} 的白名单内"
            yield {
                "type": "tool",
                "name": name,
                "args": _tool_args(raw_args),
                "step": step,
                "valid": ok,
                "reason": reason,
            }
        pending.clear()

    try:
        for chunk in agent.stream(
            {"messages": [("user", req.question)]},
            config=config,
            stream_mode="messages",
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
                yield from flush()
                raw = str(msg.content).replace("\n", " ")
                preview = raw[:TOOL_PREVIEW_LEN]
                if len(raw) > TOOL_PREVIEW_LEN:
                    preview += "..."
                yield {"type": "tool_result", "preview": preview}
            elif isinstance(msg, AIMessageChunk) and msg.content:
                yield from flush()
                answer_parts.append(msg.content)
                yield {"type": "delta", "content": msg.content}
        yield from flush()
    except Exception as exc:
        # 递归超限等异常：作为事件回传，不抛给上层（否则会再补一条 error）
        yield {"type": "error", "message": f"Agent 执行中断：{exc}"}
