"""Agent 调用轨迹可视化：内存 recorder + 最近轨迹查询。

轨迹树结构（与前端 TracePage 契约一致）：
    {
      "runId": str,
      "question": str,
      "startedAt": iso,
      "durationMs": int,
      "sample": bool,          # 样例数据标记（无真实数据时）
      "spans": [
        {"name": "agent", "children": [
          {"name": "model", "latencyMs": int, "tokens": int},
          {"name": "tool", "tool": "search_meter_kb", "latencyMs": int, "ok": bool}
        ]}
      ]
    }

真实写入走 POST /trace/record（供后续接入真实 Agent 埋点）；无真实数据时
GET /trace/recent 从最近评测 run 生成样例轨迹（sample=true），保证可视化可用。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel, Field

from meter_kb.ragas_eval import runner

router = APIRouter(prefix="/trace", tags=["调用轨迹"])

_MAX_RECORDS = 20  # 内存最多保留的轨迹条数（FIFO 丢弃最旧）
_records: list[dict] = []


class TraceIn(BaseModel):
    """单条轨迹写入请求（字段均可选，缺省自动补齐）。"""

    runId: str | None = None
    question: str = ""
    startedAt: str | None = None
    durationMs: int = 0
    spans: list[dict] = Field(default_factory=list)
    sample: bool = False


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_trace(trace: dict) -> dict:
    """写入一条轨迹到内存 recorder，超出上限时丢弃最旧记录。"""
    entry = dict(trace)
    entry.setdefault("runId", uuid.uuid4().hex)
    entry.setdefault("startedAt", _now_iso())
    entry.setdefault("durationMs", 0)
    entry.setdefault("spans", [])
    _records.append(entry)
    if len(_records) > _MAX_RECORDS:
        del _records[: len(_records) - _MAX_RECORDS]
    return entry


def _case_span(case: dict) -> dict:
    """把一条评测用例转成 agent → model/tool 的调用树 span。"""
    latency = int(case.get("latencyMs") or 0)
    scores = case.get("scores") or {}
    ok = bool(case.get("passed"))
    # 按耗时粗粒度拆分：生成（model）约 60%，检索（tool）约 40%，token 按延迟估算
    return {
        "name": "agent",
        "children": [
            {
                "name": "model",
                "latencyMs": int(latency * 0.6),
                "tokens": max(1, latency // 4),
            },
            {
                "name": "tool",
                "tool": "search_meter_kb",
                "latencyMs": int(latency * 0.4),
                "ok": ok,
            },
        ],
    }


def _sample_traces(limit: int = 2) -> list[dict]:
    """无真实数据时，从最近评测 run 生成样例轨迹（前 3 条用例 → span）。"""
    rows = runner.list_runs(None, limit)
    traces: list[dict] = []
    for row in rows:
        run = runner.get_run(row.get("id"))
        if not run:
            continue
        cases = (run.get("cases") or [])[:3]
        if not cases:
            continue
        traces.append(
            {
                "runId": run.get("runId"),
                "question": cases[0].get("group") or "评测样例",
                "startedAt": run.get("createdAt") or _now_iso(),
                "durationMs": run.get("durationMs") or 0,
                "sample": True,
                "spans": [_case_span(c) for c in cases],
            }
        )
    return traces


@router.get("/recent")
def recent(limit: int = 20) -> dict:
    """最近若干次 Agent 调用的轨迹树；无真实数据时回退到最近评测样例。"""
    items = _records[-limit:] if limit > 0 else list(_records)
    if items:
        return {"traces": items, "sample": False, "count": len(items)}
    sample = _sample_traces(2)
    return {"traces": sample, "sample": True, "count": len(sample)}


@router.post("/record")
def record(body: TraceIn) -> dict:
    """写入一条真实调用轨迹（供后续接入真实 Agent 埋点）。"""
    return record_trace(body.model_dump())