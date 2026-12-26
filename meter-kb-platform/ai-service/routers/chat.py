"""流式问答路由：SSE 协议翻译 + 会话锁 + 记忆归档，业务分流交给 services/routing。

事件协议（data 为 JSON）：
  {type:'route', mode, files?, reason?}  分流结果（告知走了直答/审核/RAG/Agent）
  {type:'tool', name, args, step} 模型发起工具调用（含入参与第几步）
  {type:'tool_result', preview} 工具返回预览
  {type:'delta', content}      回答增量文本
  {type:'warn', message}       触发工具调用上限等提示
  {type:'guard', message, reason} 回答保真校验未通过（ANSWER_GUARD.mode=warn 时）
  {type:'cache_hit', similarity} 命中语义缓存（本轮 0 token 消耗）
  {type:'done', toolCalls, tokens, quota} 本轮结束（含本轮 token 用量与配额余量）
  {type:'error', message}      异常
"""

import json
import threading
import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import iterate_in_threadpool

from app_state import state
from meter_kb.config import MAX_TOOL_CALLS
from meter_kb.quotas.state import reset_degraded, set_degraded
from meter_kb.token_meter import (
    call_context,
    consume,
    count_tokens,
    drain,
    get_store,
    precheck,
)
from schemas import ChatRequest
from services.quota_gate import get_gate
from services.routing import answer_events

router = APIRouter()

# 模式 = 预算字典（业界 fast / balanced / deep 的本质差异就是 search budget 不同）：
# fast 少调工具尽快出答案，auto 用全局默认，deep 允许更多轮工具编排。
# 这里只做上限收敛，仍受全局 MAX_TOOL_CALLS 约束，管理员调小后三档都不会越界。
MODE_TOOL_BUDGET = {"fast": 4, "auto": 8, "deep": 12}


def _tool_budget(mode: str) -> int:
    """按模式取本轮工具预算。"""
    base = int(MAX_TOOL_CALLS or 8)
    if mode == "fast":
        return max(2, min(MODE_TOOL_BUDGET["fast"], base))
    if mode == "deep":
        return max(base, min(MODE_TOOL_BUDGET["deep"], int(base * 1.5)))
    return max(2, base)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


_GUARD_HINT = (
    "\n\n> ⚠️ 校验提示：本轮回答中有部分内容未能从检索到的资料里找到支撑"
    "（数字或结论可能来自模型自身知识）。关键参数请以原文为准。"
)


def _check_answer_faithful(question: str, answer: str) -> dict | None:
    """对话链路里的回答保真校验；关闭 / 过短 / 无资料 / 异常都返回 None。

    流式回答已经逐字推给前端，无法事后撤回，所以这里只「如实告知」：
    结果随 done 事件回传（answerGuard），mode=warn 时在末尾追加一句提示。
    不做「静默替换答案」——那会让用户以为看到了完整回答。
    """
    from meter_kb.config import ANSWER_GUARD

    if not ANSWER_GUARD.get("enabled", False):
        return None
    text = (answer or "").strip()
    if len(text) < int(ANSWER_GUARD.get("min_chars", 80)):
        return None
    try:
        from meter_kb.rag_guard.hallucination import guard_answer

        from services.routing import _retrieve_nodes

        nodes = [getattr(n, "node", n) for n in (_retrieve_nodes(question) or [])]
        if not nodes:
            return None
        result = guard_answer(text, nodes, question)
    except Exception as exc:  # noqa: BLE001 校验失败不影响已完成的回答
        print(f"  [答案校验跳过] {type(exc).__name__}: {exc}", flush=True)
        return None

    checked = result.get("verified") or {}
    info = {
        "blocked": bool(result.get("blocked")),
        "reason": str(result.get("reason") or ""),
        "unsupportedSentences": len(checked.get("unsupported_sentences") or []),
        "mode": str(ANSWER_GUARD.get("mode", "log")),
    }
    if info["blocked"]:
        print(
            f"  [答案校验] 未通过（mode={info['mode']}）：{info['reason']}",
            flush=True,
        )
    return info



def _archive_user_once(state, thread_id: str, question: str) -> None:
    """归档用户原文：上一次提问还没得到回答时，重复提交只记一次。

    实测（会话 7）：历史里出现 3 条完全相同的用户提问，却只有 1 条回答。
    原因是客户端重试 / SSE 重连会用同一个 thread_id 重发同一问题，而失败的那两轮
    在归档前就中断了（没有 assistant 记录），旧逻辑每次请求都 append 一条 user，
    前端就渲染出 3 个相同的蓝色气泡。

    判据只看「最近一条归档」：是 assistant → 新的一轮，照常归档；
    是 user 且内容相同 → 上一轮没答完，视为重试，跳过。
    """
    try:
        history = state.memory.list_archive(thread_id)
    except Exception:  # noqa: BLE001 读历史失败就照常归档，不阻断主流程
        history = []
    for row in reversed(history):
        role = row.get("role")
        if role == "assistant":
            break
        if role == "user":
            if row.get("content") == question:
                return
            break
    state.memory.archive_append(thread_id, "user", question)


def _stream_answer(req: ChatRequest, reservation_id: str | None = None,
                   degraded: bool = False, is_closed=None):
    """同步生成器：FastAPI 自动放线程池执行，不阻塞事件循环。

    is_closed：客户端断开标记（由异步包装层设置），命中后立即 return 触发 finally 结算。
    """
    lock = state.thread_lock(req.thread_id)
    if not lock.acquire(blocking=False):
        yield _sse({"type": "error", "message": "当前会话正在回答中，请稍候"})
        return

    # 配额超额降级：本轮所有 LLM 调用切到轻量模型（contextvar，随线程池传递）
    degrade_token = set_degraded(True) if degraded else None
    gate = get_gate()

    # 上一轮的后台摘要压缩可能还在跑，先等它结束再读对话状态
    state.wait_compaction(req.thread_id)

    user_id = req.user_id or "anonymous"
    run_id = uuid.uuid4().hex
    store = get_store()

    # 配额预检：按本轮问题规模粗估，超额直接拒绝（未开启配额时恒放行）
    if store is not None:
        check = precheck(store, user_id, req.username, count_tokens(req.question) + 2000)
        if not check["allowed"]:
            yield _sse(
                {
                    "type": "error",
                    "message": (
                        f"Token 配额已用尽（已用 {check['used']}/{check['quota']}，"
                        f"周期 {check['periodKey']}），请联系管理员在「Token 中台」调整额度"
                    ),
                    "quota": check,
                }
            )
            lock.release()
            return

    answer_parts: list[str] = []
    original_question = req.question
    tool_calls = 0
    legal_calls = 0
    tool_budget = _tool_budget(req.mode)
    try:
        # 埋点上下文：本轮所有 LLM 调用都归属到该用户 / 会话 / run_id
        with call_context(
            user_id=user_id,
            username=req.username,
            role=req.role,
            department=req.department,
            scene="chat",
            mode=req.mode,
            thread_id=req.thread_id,
            run_id=run_id,
        ):
            for payload in answer_events(req, answer_parts):
                if is_closed is not None and is_closed():
                    # 客户端已断开：立即退出，让 finally 释放配额预扣与在飞计数
                    return
                if payload.get("type") == "tool":
                    tool_calls += 1
                    if payload.get("valid", True):
                        legal_calls += 1
                    if tool_calls >= tool_budget:
                        yield _sse(
                            {
                                "type": "warn",
                                "message": (
                                    f"工具调用已达 {tool_budget} 次上限"
                                    f"（{req.mode} 模式），本轮不再继续调用"
                                ),
                            }
                        )
                yield _sse(payload)

        # 一轮结束：归档原文（不含超长附件正文）+ 后台异步触发摘要压缩，
        # 先把 done 发给前端，避免用户看到回答后还在等后端压缩
        full_answer = "".join(answer_parts)
        if not full_answer.strip():
            # 最后一道兜底：所有分流分支都没产出可见文本（空白分片 / 被防护中止）。
            # 实测 deep 模式打满工具预算时会出现，前端气泡显示「（无回答内容）」。
            full_answer = "本轮未生成有效回答，请换个问法或补充关键参数后重试。"
            answer_parts.clear()
            answer_parts.append(full_answer)
            yield _sse({"type": "delta", "content": full_answer})
        # 回答保真校验（结果随 done 回传；warn 模式下在末尾追加提示）
        guard_info = _check_answer_faithful(req.question, full_answer)
        if guard_info and guard_info["blocked"] and guard_info["mode"] == "warn":
            full_answer = full_answer.rstrip() + _GUARD_HINT
            answer_parts.append(_GUARD_HINT)
            yield _sse(
                {
                    "type": "guard",
                    "message": _GUARD_HINT.strip(),
                    "reason": guard_info["reason"],
                }
            )
        names = [
            str(a.get("fileName", ""))
            for a in (req.attachments or [])
            if isinstance(a, dict) and a.get("fileName")
        ]
        archived_question = original_question + (
            "\n[附件: " + ", ".join(names) + "]" if names else ""
        )
        try:
            _archive_user_once(state, req.thread_id, archived_question)
            state.memory.archive_append(req.thread_id, "assistant", full_answer)
            state.schedule_compaction(req.thread_id)
            # 后台抽取跨会话画像 / 长期事实（失败不影响本轮回答）
            state.schedule_profile(req.thread_id, user_id)
        except Exception as memory_exc:
            # 记忆归档/压缩故障不应把已经完成的回答变成 error，也不能阻止 done
            print(f"  [记忆归档失败，不影响本轮回答] {memory_exc}", flush=True)

        # 本轮用量结算：先把队列落库，再按 run_id 汇总，最后按实际 token 扣减配额
        usage = {"calls": 0, "promptTokens": 0, "completionTokens": 0,
                 "totalTokens": 0, "cacheHits": 0}
        quota = None
        if store is not None:
            drain()
            usage = store.summary_by_run(run_id)
            quota = consume(store, user_id, usage["totalTokens"], req.username)
        # 预扣结算：按本轮真实 token 退还差额（预扣时按「问题 + 预留输出」占住）
        try:
            gate.finish(reservation_id, user_id, usage["totalTokens"])
        except Exception:  # noqa: BLE001 结算失败不影响回答
            pass
        yield _sse(
            {
                "type": "done",
                "toolCalls": tool_calls,
                "tokens": usage,
                "quota": quota,
                "degraded": bool(degraded),
                "answerGuard": guard_info,
                "actionStats": {
                    "total": tool_calls,
                    "legal": legal_calls,
                    "illegal": tool_calls - legal_calls,
                    "legalRate": (
                        round(legal_calls / tool_calls, 4) if tool_calls else None
                    ),
                },
            }
        )
    except Exception as exc:
        try:
            gate.finish(reservation_id, req.user_id or "anonymous", 0, failed=True)
        except Exception:  # noqa: BLE001
            pass
        yield _sse({"type": "error", "message": str(exc)})
    finally:
        # 兜底结算：客户端断开时生成器抛 GeneratorExit（BaseException，不是 Exception），
        # 上面的 except 不会执行，预扣与在飞计数会永久泄漏 → 每用户在飞并发被占满，
        # 后续请求全部 429。gate.finish 幂等（已结算的返回 duplicate），重复调用安全。
        try:
            gate.finish(reservation_id, req.user_id or "anonymous", 0, failed=True)
        except Exception:  # noqa: BLE001 结算失败不影响连接关闭
            pass
        if degrade_token is not None:
            reset_degraded(degrade_token)
        lock.release()


async def _stream_answer_async(req: ChatRequest, reservation_id: str | None,
                               degraded: bool):
    """把同步生成器包成异步生成器，保证客户端断开时能释放配额。

    Starlette 对同步迭代器在客户端断开时不会 close()，同步生成器的 finally 不会执行，
    预扣与在飞计数会永久泄漏（表现为后续请求 429 并发超限）。异步生成器会被
    aclose()，这里再 close() 同步生成器并置断开标记，双保险触发其 finally。
    """
    closed = threading.Event()
    gen = _stream_answer(req, reservation_id, degraded, closed.is_set)
    try:
        async for chunk in iterate_in_threadpool(gen):
            yield chunk
    finally:
        closed.set()
        try:
            gen.close()
        except Exception:  # noqa: BLE001 生成器正在执行时 close 会抛错，忽略
            pass


@router.post("/chat")
def chat(req: ChatRequest):
    """配额闸门 + SSE 流式回答：拒绝时返回 429 + Retry-After，超额可降级到轻量模型。"""
    user_id = req.user_id or "anonymous"
    decision, reservation_id = get_gate().admit(
        user_id=user_id, question=req.question or ""
    )
    if decision.action == "reject":
        retry_after = max(1, round((decision.retry_after_ms or 60000) / 1000))
        return JSONResponse(
            status_code=429,
            content={
                "detail": decision.reason,
                "retryAfter": retry_after,
                "dimensions": decision.dimensions,
            },
            # 只放 ASCII 头：HTTP 头必须是 latin-1，中文 reason 放 body 里
            headers={"Retry-After": str(retry_after)},
        )
    return StreamingResponse(
        _stream_answer_async(req, reservation_id, decision.action == "degrade"),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Quota-Action": decision.action,
            "X-Quota-Alerts": ",".join(decision.alerts),
        },
    )
