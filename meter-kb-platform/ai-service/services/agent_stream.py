"""Agent 流式翻译：把 LangGraph 消息流翻译成思维链事件（工具名/入参/步序/返回预览）。

传输层逻辑，与 routers/chat.py 的 SSE 协议配套；分流决策见 services/routing.py。
"""

import json

from langchain_core.messages import AIMessageChunk, ToolMessage

from app_state import state
from meter_kb.config import AGENT_RECURSION_LIMIT, LOOP_GUARD, LOOP_GUARD_PROFILE
from meter_kb.loop_guard import LoopGuard, alert as loop_alert, recover_strategy
from meter_kb.skills import Principal
from meter_kb.skills.access import identity_config
from meter_kb.tools import validate_action
from schemas import ChatRequest

TOOL_PREVIEW_LEN = 200  # 工具返回预览长度，避免把整段检索原文推给前端
TOOL_ARGS_LEN = 300  # 工具入参在事件里的最大长度

# 触发 strict 档的关键词：排查 / 诊断 / 定位类任务用更严阈值
STRICT_KEYWORDS = ("排查", "诊断", "定位")


def _normalize_profile(name) -> str:
    """档位名归一：只认 default / strict，其它回退 default。"""
    return "strict" if str(name or "").strip().lower() == "strict" else "default"


def _resolve_profile(question: str) -> str:
    """本轮防护档位：全局档位为 strict 时全用 strict；否则按提问关键词升级。"""
    if _normalize_profile(LOOP_GUARD_PROFILE) == "strict":
        return "strict"
    if any(k in (question or "") for k in STRICT_KEYWORDS):
        return "strict"
    return "default"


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


def _new_guard(question: str) -> LoopGuard | None:
    """按档位构造死循环防护器；关闭时返回 None（行为与改造前一致）。"""
    if not LOOP_GUARD.get("enabled", True):
        return None
    profile = _resolve_profile(question)
    kwargs = _profile_kwargs(profile)
    try:
        guard = LoopGuard(profile=profile, **kwargs)
    except TypeError:  # 兼容尚未支持 profile 的 LoopGuard
        guard = LoopGuard(**kwargs)
    guard.start()
    return guard


def _observe_guard(guard, step: int, tool: str | None = None, args=None,
                   output_text: str = "", ctx_chars: int = 0, error=None):
    """统一 observe 入口：透传 error=（节点异常），旧版 observe 不识别时自动降级。"""
    if guard is None:
        return None
    try:
        return guard.observe(step, tool=tool, args=args, output_text=output_text,
                             ctx_chars=ctx_chars, error=error)
    except TypeError:
        return guard.observe(step, tool=tool, args=args, output_text=output_text,
                             ctx_chars=ctx_chars)


def _build_partial(guard, sig, answer_text: str, step: int):
    """critical 触发时生成部分结果（已收集事实 + 缺口 + 下一步），不支持时返回 None。"""
    builder = getattr(guard, "build_partial", None)
    if builder is None:
        return None
    facts = [ln.strip() for ln in (answer_text or "").splitlines() if ln.strip()][:20]
    try:
        return builder(
            facts=facts,
            evidence=[],
            timeline=[{"at": step, "event": f"step {step}：{sig.kind}: {sig.detail}"}],
            unconfirmed=[sig.detail] if sig.detail else [],
            missing_evidence=["本轮流式执行被防护中断，缺少可支撑结论的完整证据链"],
            next_steps=["缩小问题范围或补充关键参数后重试"],
        )
    except Exception:  # noqa: BLE001 部分结果生成失败不应影响流式收尾
        return None


def _finalize_text(partial) -> str:
    """用 finalize_message 渲染部分结果文本；函数缺失时退化为 to_markdown。"""
    try:
        from meter_kb.partial_result import finalize_message

        return finalize_message(partial)
    except Exception:  # noqa: BLE001
        try:
            return partial.to_markdown()
        except Exception:  # noqa: BLE001
            return "本轮未形成可验证的最终结论（已触发死循环防护），请补充关键信息后重试。"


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
    同时挂载 LoopGuard：重复调用 / 参数重复 / 无进展 / 步数 / 超时 / 上下文溢出
    触发 critical 时，发 ``{"type":"guard",...}`` 事件并按策略定稿或中止，避免无限流。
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
    # 死循环防护：阈值从配置中心读取，关闭时 guard=None（行为与改造前一致）
    guard = _new_guard(req.question)
    aborted = False
    partial_state: dict = {"pr": None}  # 走了部分结果时保存实例，用于收尾替换 answer

    # key=调用序号 → {name, parts}；收到工具结果或纯文本回复时统一 flush
    pending: dict[int, dict] = {}
    step = 0

    def _ctx_chars() -> int:
        return sum(len(p) for p in answer_parts)

    def _handle_signal(sig) -> tuple[list[dict], str]:
        """critical 触发：发 guard 事件（含 partial 标记）+ 可选 partial_result 事件。"""
        strategy = recover_strategy(sig)
        action = strategy.get("action", "")
        loop_alert(sig, ctx_info={"scene": "agent_stream", "mode": mode,
                                  "thread_id": req.thread_id})
        pr = None
        # critical + 部分结果开关打开（且不是「重置上下文后继续」）时生成部分结果
        if (
            guard is not None
            and guard.should_abort(sig)
            and action != "reset_context"
            and LOOP_GUARD.get("partial_result_enabled", True)
        ):
            pr = _build_partial(guard, sig, "".join(answer_parts), step)
        events = [
            {
                "type": "guard",
                "signal": sig.to_dict(),
                "action": action,
                "detail": sig.detail,
                "partial": pr is not None,
            }
        ]
        if pr is not None:
            partial_state["pr"] = pr
            try:
                data = pr.to_dict()
            except Exception:  # noqa: BLE001
                data = {}
            data["steps_used"] = step
            try:
                data["elapsed_s"] = guard.snapshot().get("elapsed")
            except Exception:  # noqa: BLE001
                data["elapsed_s"] = None
            events.append({"type": "partial_result", "data": data})
        return events, action

    def flush():
        nonlocal step, aborted
        for idx in sorted(pending):
            if aborted:
                break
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
            if guard is not None:
                sig = _observe_guard(
                    guard, step, tool=name, args=args_obj, ctx_chars=_ctx_chars()
                )
                if sig is not None:
                    events, action = _handle_signal(sig)
                    yield from events
                    if guard.should_abort(sig):
                        if action == "reset_context":
                            guard.reset()
                        aborted = True
                        break
        pending.clear()

    try:
        # 跨会话画像 / 长期事实注入：按 user_id 读长期记忆，拼在本轮问题之前。
        # 读取失败一律退回原始问题，绝不影响本轮回答。
        question = req.question
        try:
            from meter_kb.config import MEMORY_ENHANCE

            profile_store = getattr(state, "profile_store", None)
            if MEMORY_ENHANCE.get("profile_enabled", False) and profile_store is not None:
                profile_text = profile_store.render(req.user_id or "")
                if profile_text:
                    question = f"{profile_text}\n\n【本轮问题】\n{req.question}"
        except Exception:
            question = req.question

        for chunk in agent.stream(
            {"messages": [("user", question)]},
            config=config,
            stream_mode="messages",
        ):
            if aborted:
                break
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
                if aborted:
                    break
                raw = str(msg.content).replace("\n", " ")
                preview = raw[:TOOL_PREVIEW_LEN]
                if len(raw) > TOOL_PREVIEW_LEN:
                    preview += "..."
                yield {"type": "tool_result", "preview": preview}
                if guard is not None:
                    sig = _observe_guard(
                        guard,
                        max(step, 1),
                        output_text=raw[:500],
                        ctx_chars=_ctx_chars() + len(raw),
                    )
                    if sig is not None:
                        events, action = _handle_signal(sig)
                        yield from events
                        if guard.should_abort(sig):
                            if action == "reset_context":
                                guard.reset()
                            aborted = True
            elif isinstance(msg, AIMessageChunk) and msg.content:
                yield from flush()
                if aborted:
                    break
                answer_parts.append(msg.content)
                yield {"type": "delta", "content": msg.content}
                if guard is not None and isinstance(msg.content, str):
                    sig = _observe_guard(
                        guard,
                        max(step, 1),
                        output_text=msg.content,
                        ctx_chars=_ctx_chars(),
                    )
                    if sig is not None:
                        events, action = _handle_signal(sig)
                        yield from events
                        if guard.should_abort(sig):
                            if action == "reset_context":
                                guard.reset()
                            aborted = True
        if not aborted:
            yield from flush()
    except Exception as exc:
        # 递归超限等异常：作为事件回传，不抛给上层（否则会再补一条 error）
        if guard is not None:
            try:
                _observe_guard(
                    guard,
                    max(step, 1),
                    ctx_chars=_ctx_chars(),
                    error=f"{type(exc).__name__}: {exc}",
                )
            except Exception:  # noqa: BLE001 记录异常信号失败不影响回传
                pass
        yield {"type": "error", "message": f"Agent 执行中断：{exc}"}
    # 走了部分结果：最终 answer 用 finalize_message(pr) 覆盖，SSE 结构不变
    if partial_state.get("pr") is not None:
        try:
            text = _finalize_text(partial_state["pr"])
            answer_parts.clear()
            answer_parts.append(text)
        except Exception:  # noqa: BLE001 收尾替换失败时保留已流式输出
            pass
