"""多 Agent 协作路由：SSE 实时推送调度轨迹，支持任务分发 / 聚合 / 评审返工。

协议与 /chat 保持一致（{type:...} 的 SSE 事件），额外事件类型：
  agent_start / agent_end / dispatch / tool / warn / error / done
  approval_required / approval_resolved / hitl_pending（人在回路）
"""

import json
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from identity import current_principal
from meter_kb.multiagent import (
    build_graph,
    build_runtime_resources,
    new_run_state,
    set_event_sink,
    set_runtime,
)
from meter_kb.resource_serde import RESOURCE_KEYS
from meter_kb.quotas.state import reset_degraded, set_degraded
from meter_kb.token_meter import call_context, count_tokens, drain, get_store, precheck, consume

from app_state import state
from services.quota_gate import get_gate

router = APIRouter(prefix="/agents", tags=["多Agent协作"])

_RUNS_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "agent_runs.json"
_lock = threading.Lock()


def _sse(payload: dict) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


class AgentRunIn(BaseModel):
    task: str = Field(min_length=1, max_length=2000)
    mode: str = Field(default="deep", pattern="^(fast|deep)$")
    thread_id: str = Field(default="")


class ResumeIn(BaseModel):
    action: str = Field(pattern="^(proceed|revise|terminate)$")
    note: str = Field(default="", max_length=1000)


def _take_events(events: list, trace: list) -> list:
    """排空事件队列并记入 trace（interrupt 前的尾事件也要补发）。"""
    out = []
    while events:
        ev = events.pop(0)
        trace.append(ev)
        out.append(ev)
    return out


async def _pending_interrupt(graph, config) -> dict | None:
    """图是否停在 approval 节点的 interrupt() 上；是则返回问题载荷。"""
    try:
        snap = await graph.aget_state(config)
    except Exception:  # noqa: BLE001 checkpointer 不可用时按未挂起处理
        return None
    if "approval" not in tuple(getattr(snap, "next", ()) or ()):
        return None
    for task in getattr(snap, "tasks", ()) or ():
        for intr in getattr(task, "interrupts", ()) or ():
            value = getattr(intr, "value", None)
            if isinstance(value, dict):
                return value
    return {
        "threadId": (config.get("configurable") or {}).get("thread_id", ""),
        "summary": "等待人工确认",
    }


def _load_runs() -> list[dict]:
    try:
        if _RUNS_PATH.exists():
            return json.loads(_RUNS_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return []


def _save_run(record: dict) -> None:
    with _lock:
        rows = _load_runs()
        rows.insert(0, record)
        rows = rows[:50]
        _RUNS_PATH.parent.mkdir(parents=True, exist_ok=True)
        _RUNS_PATH.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def _now_iso() -> str:
    import datetime

    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


@router.get("/graph")
def graph_schema() -> dict:
    """返回多 Agent 工作流拓扑，供前端渲染协作图。"""
    from meter_kb.multiagent import GRAPH_SCHEMA

    return GRAPH_SCHEMA


@router.get("/runs")
def runs(limit: int = 20) -> list[dict]:
    """历史协作记录（不含完整证据体，仅摘要）。"""
    rows = _load_runs()
    return [
        {
            "runId": r.get("runId"),
            "task": r.get("task"),
            "mode": r.get("mode"),
            "status": r.get("status"),
            "createdAt": r.get("createdAt"),
            "durationMs": r.get("durationMs"),
            "traceCount": len(r.get("trace") or []),
            "answerChars": len(r.get("answer") or ""),
        }
        for r in rows[:limit]
    ]


@router.get("/runs/pending")
async def pending_runs(limit: int = 20) -> dict:
    """列出当前停在人工闸门（interrupt）上的协作任务，供前端展示待确认列表。

    必须声明在 /runs/{run_id} 之前，否则 "pending" 会被当成 run_id 匹配掉。
    """
    cp = getattr(state, "checkpointer", None)
    if cp is None or not hasattr(cp, "list"):
        return {"items": [], "total": 0, "source": "no-checkpointer"}
    graph = build_graph(state.index, checkpointer=cp)
    seen: set[str] = set()
    items: list[dict] = []
    for tup in cp.list(None, limit=max(limit * 5, 50)):
        cfg = getattr(tup, "config", None) or {}
        tid = (cfg.get("configurable") or {}).get("thread_id")
        if not tid or tid in seen:
            continue
        # 只看多 Agent 图自己创建的线程（ma- 前缀）：对话线程的 checkpoint 里
        # 有记忆压缩写的 RemoveMessage，用多 Agent 的 messages reducer 回放会报
        # "Attempting to delete a message with an ID that doesn't exist"。
        if not tid.startswith("ma-"):
            continue
        seen.add(tid)
        try:
            snap = await graph.aget_state({"configurable": {"thread_id": tid}})
        except Exception:  # noqa: BLE001 历史线程状态不可回放时跳过，不影响列表
            continue
        if "approval" not in tuple(getattr(snap, "next", ()) or ()):
            continue
        payload = None
        for task in getattr(snap, "tasks", ()) or ():
            for intr in getattr(task, "interrupts", ()) or ():
                if isinstance(getattr(intr, "value", None), dict):
                    payload = intr.value
                    break
        items.append({"threadId": tid, "payload": payload})
        if len(items) >= limit:
            break
    return {"items": items, "total": len(items), "source": "checkpointer"}


@router.get("/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    for row in _load_runs():
        if row.get("runId") == run_id:
            return row
    return {"error": "not found"}


@router.post("/runs/{thread_id}/resume")
def resume(thread_id: str, req: ResumeIn, p=Depends(current_principal)):
    """人工确认后从断点续跑：Command(resume=...) 把决策送回 interrupt()。"""
    user_id = p.user_id or "anonymous"
    return StreamingResponse(
        _resume_async(thread_id, req, user_id, p.username or ""),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _resume_async(thread_id: str, req: ResumeIn, user_id: str, username: str):
    """续跑：不重新发起任务，直接从挂起的断点继续执行。"""
    from langgraph.types import Command

    run_id = uuid.uuid4().hex
    store = get_store()
    events: list[dict] = []
    set_event_sink(events)
    trace: list[dict] = []
    final_state: dict = {}
    answer, status, pending = "", "ok", None
    runtime_token = None
    graph = build_graph(state.index, checkpointer=state.checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    # 资源对象落盘时被剥离为 None，恢复前通过上下文重新注入（否则检索节点拿不到索引）
    try:
        snap = await graph.aget_state(config)
        values = getattr(snap, "values", None) or {}
    except Exception:  # noqa: BLE001 状态不可回放时按空值处理，资源仍会重新注入
        values = {}
    # 边界：thread_id 不存在 / 任务已完成 / 没有待确认闸门时不能直接 resume，
    # 否则 LangGraph 会在无 checkpoint 的状态上抛 KeyError('task')。
    # 这里显式返回可读错误 + done 事件，保证前端能正常收尾。
    if await _pending_interrupt(graph, config) is None:
        yield _sse({
            "type": "error",
            "agent": "system",
            "text": "当前任务没有待确认的人工闸门（可能已完成或 thread_id 无效），无法续跑",
        })
        yield _sse({
            "type": "done", "runId": run_id, "answer": "",
            "tokens": {"calls": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0},
            "durationMs": 0, "cost": 0.0, "costCalls": 0,
        })
        return
    runtime = build_runtime_resources(
        values.get("task", ""), values.get("intent", ""), state.index,
        getattr(state, "research_worker", None),
    )
    import time as _time

    t0 = _time.time()
    try:
        with call_context(user_id=user_id, username=username, role="USER",
                          scene="multiagent", mode="resume", thread_id=thread_id,
                          run_id=run_id):
            runtime_token = set_runtime(runtime)
            try:
                async for update in graph.astream(
                    Command(resume={"action": req.action, "note": req.note}),
                    config=config, stream_mode="updates",
                ):
                    if isinstance(update, dict):
                        for node_out in update.values():
                            if isinstance(node_out, dict) and (
                                "total_cost" in node_out or "answer" in node_out
                            ):
                                final_state.update(node_out)
                    for ev in _take_events(events, trace):
                        yield _sse(ev)
                for ev in _take_events(events, trace):
                    yield _sse(ev)
                pending = await _pending_interrupt(graph, config)
            except Exception as exc:  # noqa: BLE001
                status = "error"
                ev = {"type": "error", "agent": "system", "text": str(exc)}
                trace.append(ev)
                yield _sse(ev)

        if pending is not None:
            # 多轮闸门：本轮决策后又触发新的未验证结论，继续挂起
            status = "pending_human"
            yield _sse({"type": "hitl_pending", "threadId": thread_id, "runId": run_id,
                        "payload": pending})
        else:
            for ev in trace:
                if isinstance(ev.get("answer"), str) and ev["answer"]:
                    answer = ev["answer"]
            usage = {"calls": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0}
            if store is not None:
                drain()
                usage = store.summary_by_run(run_id)
                consume(store, user_id, usage["totalTokens"], username)
            yield _sse({"type": "done", "runId": run_id, "answer": answer, "tokens": usage,
                        "durationMs": int((_time.time() - t0) * 1000),
                        "cost": round(float(final_state.get("total_cost") or 0.0), 6),
                        "costCalls": int(final_state.get("cost_calls") or 0)})
        _save_run({
            "runId": run_id, "task": f"[resume] {thread_id}", "mode": "resume",
            "thread_id": thread_id, "user_id": user_id, "status": status,
            "answer": answer, "trace": trace,
            "durationMs": int((_time.time() - t0) * 1000), "createdAt": _now_iso(),
        })
    finally:
        set_event_sink(None)
        if runtime_token is not None:
            set_runtime(None)


@router.post("/run")
def run(req: AgentRunIn, p=Depends(current_principal)):
    """配额闸门 + SSE 多 Agent 任务：拒绝返回 429 + Retry-After，超额可降级。"""
    user_id = p.user_id or "anonymous"
    decision, reservation_id = get_gate().admit(
        user_id=user_id, question=req.task or ""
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
            headers={"Retry-After": str(retry_after)},
        )
    return StreamingResponse(
        _stream_async(req, user_id, p.username or "", reservation_id,
                      decision.action == "degrade"),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Quota-Action": decision.action,
        },
    )


async def _stream_async(req: AgentRunIn, user_id: str, username: str,
                        reservation_id: str | None = None, degraded: bool = False):
    """异步流式实现：边跑图边把事件队列推给前端。"""
    thread_id = req.thread_id or f"ma-{uuid.uuid4().hex[:12]}"
    run_id = uuid.uuid4().hex
    store = get_store()
    gate = get_gate()
    degrade_token = set_degraded(True) if degraded else None
    if store is not None:
        check = precheck(store, user_id, username, count_tokens(req.task) + 6000)
        if not check["allowed"]:
            yield _sse({"type": "error", "message": "Token 配额不足，无法发起多 Agent 任务",
                        "quota": check})
            gate.finish(reservation_id, user_id, 0, failed=True)
            if degrade_token is not None:
                reset_degraded(degrade_token)
            return

    events: list[dict] = []
    set_event_sink(events)
    # 传入 checkpointer 让图可断点恢复；未配置记忆后端时为 None，行为与改造前一致
    graph = build_graph(state.index, checkpointer=state.checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    initial = new_run_state(req.task, req.mode, thread_id, state.index)
    # 注入「真 agent」research worker：命中后 research 节点可自主决定检索次数。
    # 只在 deep 模式启用——它要多花 3~4 次模型调用，fast 模式保持固定检索省钱。
    if req.mode == "deep" and getattr(state, "research_worker", None) is not None:
        initial["research_worker"] = state.research_worker
    # 资源对象（索引 / 守卫 / 账本 / worker）不可序列化，且会以裸值写入 checkpoint。
    # 从图状态里摘出，改走运行时上下文；节点用 _res() 读取，行为不变。
    runtime_token = set_runtime(
        {k: initial.pop(k) for k in list(initial) if k in RESOURCE_KEYS}
    )
    trace: list[dict] = []
    answer, status = "", "ok"
    final_state: dict = {}
    pending_payload: dict | None = None
    import time as _time

    t0 = _time.time()
    try:
        with call_context(user_id=user_id, username=username, role="USER",
                          scene="multiagent", mode=req.mode, thread_id=thread_id,
                          run_id=run_id):
            try:
                async for update in graph.astream(initial, config=config, stream_mode="updates"):
                    # 收集节点产出：定稿节点带 total_cost / cost_breakdown，用于成本看板
                    if isinstance(update, dict):
                        for node_out in update.values():
                            if isinstance(node_out, dict) and "total_cost" in node_out:
                                final_state.update(node_out)
                    while events:
                        ev = events.pop(0)
                        trace.append(ev)
                        yield _sse(ev)
                # interrupt 前的 approval_required 事件在循环退出后才入队，必须补排空
                for ev in _take_events(events, trace):
                    yield _sse(ev)
                # 图停在 approval 节点的 interrupt() 上：真挂起，等人工确认后续跑
                pending_payload = await _pending_interrupt(graph, config)
                if pending_payload is not None:
                    status = "pending_human"
                    yield _sse({"type": "hitl_pending", "threadId": thread_id,
                                "runId": run_id, "payload": pending_payload})
                # 未启用 checkpointer，最终答案由定稿节点写入事件流
                for ev in trace:
                    if isinstance(ev.get("answer"), str) and ev["answer"]:
                        answer = ev["answer"]
            except Exception as exc:  # noqa: BLE001
                status = "error"
                ev = {"type": "error", "agent": "system", "text": str(exc)}
                trace.append(ev)
                yield _sse(ev)

        duration = int((_time.time() - t0) * 1000)
        usage = {"calls": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0}
        quota = None
        if store is not None:
            drain()
            usage = store.summary_by_run(run_id)
            quota = consume(store, user_id, usage["totalTokens"], username)
        # 预扣结算：按本轮真实 token 退还差额
        try:
            gate.finish(reservation_id, user_id, usage["totalTokens"],
                        failed=(status == "error"))
        except Exception:  # noqa: BLE001 结算失败不影响结果
            pass
        # 成本：优先用 token 中台按真实 usage 累计的金额，其次用图内账本
        cost = float(usage.get("cost") or final_state.get("total_cost") or 0.0)
        cost_calls = int(final_state.get("cost_calls") or usage.get("calls") or 0)
        # 挂起时不定稿：答案由 resume 接口续跑后产出
        if pending_payload is None:
            yield _sse({"type": "done", "runId": run_id, "answer": answer,
                        "tokens": usage, "quota": quota, "durationMs": duration,
                        "cost": round(cost, 6), "costCalls": cost_calls,
                        "degraded": bool(degraded),
                        "costBreakdown": final_state.get("cost_breakdown") or []})
        _save_run({
            "runId": run_id, "task": req.task, "mode": req.mode, "thread_id": thread_id,
            "user_id": user_id, "status": status, "answer": answer, "trace": trace,
            "tokens": usage, "durationMs": duration,
            "cost": round(cost, 6), "costCalls": cost_calls,
            "costBreakdown": final_state.get("cost_breakdown") or [],
            "createdAt": _now_iso(),
        })
    finally:
        # 兜底结算：客户端断开时生成器抛 GeneratorExit（BaseException），上面的结算
        # 不会执行，预扣与在飞计数会永久泄漏 → 后续请求 429。gate.finish 幂等。
        try:
            gate.finish(reservation_id, user_id, 0, failed=True)
        except Exception:  # noqa: BLE001 结算失败不影响连接关闭
            pass
        set_event_sink(None)
        set_runtime(None)
        if degrade_token is not None:
            reset_degraded(degrade_token)
