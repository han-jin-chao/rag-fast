"""流式问答路由：SSE 协议翻译 + 会话锁 + 记忆归档，业务分流交给 services/routing。

事件协议（data 为 JSON）：
  {type:'route', mode, files?, reason?}  分流结果（告知走了直答/审核/RAG/Agent）
  {type:'tool', name, args, step} 模型发起工具调用（含入参与第几步）
  {type:'tool_result', preview} 工具返回预览
  {type:'delta', content}      回答增量文本
  {type:'warn', message}       触发工具调用上限等提示
  {type:'cache_hit', similarity} 命中语义缓存（本轮 0 token 消耗）
  {type:'done', toolCalls, tokens, quota} 本轮结束（含本轮 token 用量与配额余量）
  {type:'error', message}      异常
"""

import json
import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse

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


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _stream_answer(req: ChatRequest, reservation_id: str | None = None,
                   degraded: bool = False):
    """同步生成器：FastAPI 自动放线程池执行，不阻塞事件循环。"""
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
                if payload.get("type") == "tool":
                    tool_calls += 1
                    if payload.get("valid", True):
                        legal_calls += 1
                    if tool_calls >= MAX_TOOL_CALLS:
                        yield _sse(
                            {
                                "type": "warn",
                                "message": f"工具调用已达 {MAX_TOOL_CALLS} 次上限，本轮不再继续调用",
                            }
                        )
                yield _sse(payload)

        # 一轮结束：归档原文（不含超长附件正文）+ 后台异步触发摘要压缩，
        # 先把 done 发给前端，避免用户看到回答后还在等后端压缩
        full_answer = "".join(answer_parts)
        names = [
            str(a.get("fileName", ""))
            for a in (req.attachments or [])
            if isinstance(a, dict) and a.get("fileName")
        ]
        archived_question = original_question + (
            "\n[附件: " + ", ".join(names) + "]" if names else ""
        )
        try:
            state.memory.archive_append(req.thread_id, "user", archived_question)
            state.memory.archive_append(req.thread_id, "assistant", full_answer)
            state.schedule_compaction(req.thread_id)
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
        if degrade_token is not None:
            reset_degraded(degrade_token)
        lock.release()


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
        _stream_answer(req, reservation_id, decision.action == "degrade"),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Quota-Action": decision.action,
            "X-Quota-Alerts": ",".join(decision.alerts),
        },
    )
