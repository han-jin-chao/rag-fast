"""多 Agent 协作路由：SSE 实时推送调度轨迹，支持任务分发 / 聚合 / 评审返工。

协议与 /chat 保持一致（{type:...} 的 SSE 事件），额外事件类型：
  agent_start / agent_end / dispatch / tool / warn / error / done
"""

import json
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from identity import current_principal
from meter_kb.multiagent import build_graph, new_run_state, set_event_sink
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


@router.get("/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    for row in _load_runs():
        if row.get("runId") == run_id:
            return row
    return {"error": "not found"}


def _now_iso() -> str:
    import datetime

    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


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
    graph = build_graph(state.index)
    config = {"configurable": {"thread_id": thread_id}}
    initial = new_run_state(req.task, req.mode, thread_id, state.index)
    trace: list[dict] = []
    answer, status = "", "ok"
    final_state: dict = {}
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
        set_event_sink(None)
        if degrade_token is not None:
            reset_degraded(degrade_token)
