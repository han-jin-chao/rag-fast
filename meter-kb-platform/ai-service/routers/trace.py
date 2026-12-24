"""Agent 调用轨迹可视化：SQLite 落库 + 最近轨迹查询 + 统计聚合。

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

落库：data/trace.db（表 traces），POST /trace/record 写库，GET /trace/recent 读库；
DB 不可用或为空时回退内存 recorder，再回退到最近评测 run 生成的样例轨迹（sample=true）。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel, Field

from meter_kb.config import TOKEN_METER
from meter_kb.cost import format_cost
from meter_kb.ragas_eval import runner

router = APIRouter(prefix="/trace", tags=["调用轨迹"])

_MAX_RECORDS = 20  # 内存兜底最多保留的轨迹条数（FIFO 丢弃最旧）
_records: list[dict] = []

# 落库路径：默认与 token 计量库同目录（data/trace.db），可用 TRACE_DB_PATH 覆盖
_TRACE_DB = os.environ.get("TRACE_DB_PATH") or str(
    Path(TOKEN_METER["db_path"]).with_name("trace.db")
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT    NOT NULL DEFAULT '',
    question    TEXT    NOT NULL DEFAULT '',
    started_at  TEXT    NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    spans_json  TEXT    NOT NULL DEFAULT '[]',
    created_at  REAL    NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_traces_created ON traces(created_at);
"""

_db_lock = threading.RLock()
_db_conn: sqlite3.Connection | None = None


class TraceIn(BaseModel):
    """单条轨迹写入请求（字段均可选，缺省自动补齐）。"""

    runId: str | None = None
    question: str = ""
    startedAt: str | None = None
    durationMs: int = 0
    spans: list[dict] = Field(default_factory=list)
    sample: bool = False


def _connect() -> sqlite3.Connection:
    """懒初始化 SQLite 连接（WAL，幂等）。"""
    global _db_conn
    with _db_lock:
        if _db_conn is None:
            os.makedirs(os.path.dirname(os.path.abspath(_TRACE_DB)), exist_ok=True)
            conn = sqlite3.connect(_TRACE_DB, check_same_thread=False, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
            conn.commit()
            _db_conn = conn
        return _db_conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_trace(row) -> dict:
    """把 traces 表行转成前端契约的轨迹对象。"""
    try:
        spans = json.loads(row["spans_json"] or "[]")
    except (ValueError, TypeError):
        spans = []
    return {
        "id": row["id"],
        "runId": row["run_id"],
        "question": row["question"],
        "startedAt": row["started_at"],
        "durationMs": row["duration_ms"],
        "spans": spans,
        "sample": False,
        "createdAt": row["created_at"],
    }


def record_trace(trace: dict) -> dict:
    """写入一条轨迹：优先落 SQLite，同时保留内存兜底。"""
    entry = dict(trace)
    entry.setdefault("runId", uuid.uuid4().hex)
    entry.setdefault("question", "")
    entry.setdefault("startedAt", _now_iso())
    entry.setdefault("durationMs", 0)
    entry.setdefault("spans", [])
    spans = entry.get("spans") or []
    try:
        conn = _connect()
        with _db_lock:
            conn.execute(
                "INSERT INTO traces(run_id,question,started_at,duration_ms,spans_json,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    entry.get("runId") or "",
                    entry.get("question") or "",
                    entry.get("startedAt") or "",
                    int(entry.get("durationMs") or 0),
                    json.dumps(spans, ensure_ascii=False),
                    datetime.now(timezone.utc).timestamp(),
                ),
            )
            conn.commit()
    except Exception as exc:  # noqa: BLE001 落库失败不影响内存兜底
        print(f"  [Trace] 落库失败（{exc}），仅保留内存", flush=True)
    _records.append(entry)
    if len(_records) > _MAX_RECORDS:
        del _records[: len(_records) - _MAX_RECORDS]
    return entry


def _db_recent(limit: int) -> list[dict]:
    """从 SQLite 读最近 limit 条轨迹（按写入顺序正序返回）。"""
    try:
        conn = _connect()
        with _db_lock:
            cur = conn.execute(
                "SELECT * FROM traces ORDER BY id DESC LIMIT ?", (int(limit),)
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception:  # noqa: BLE001 DB 不可用时回退内存
        return []
    rows.reverse()
    return [_row_to_trace(r) for r in rows]


def _collect_span_metrics(node, model_tokens: list, tool_total: list, tool_ok: list) -> None:
    """递归遍历轨迹 span：收集 model 的 token 数与 tool 的成功/总数。"""
    if isinstance(node, list):
        for item in node:
            _collect_span_metrics(item, model_tokens, tool_total, tool_ok)
        return
    if not isinstance(node, dict):
        return
    name = str(node.get("name") or node.get("type") or "").lower()
    if name == "model":
        try:
            model_tokens.append(int(node.get("tokens") or node.get("token") or 0))
        except (TypeError, ValueError):
            pass
    elif name == "tool":
        tool_total[0] += 1
        if node.get("ok"):
            tool_ok[0] += 1
    for child in node.get("children") or node.get("spans") or []:
        _collect_span_metrics(child, model_tokens, tool_total, tool_ok)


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
    """最近若干次 Agent 调用的轨迹树；优先读 SQLite，缺失时回退内存 / 评测样例。"""
    items = _db_recent(limit if limit > 0 else 1000)
    if not items:
        items = _records[-limit:] if limit > 0 else list(_records)
    if items:
        return {"traces": items, "sample": False, "count": len(items)}
    sample = _sample_traces(2)
    return {"traces": sample, "sample": True, "count": len(sample)}


@router.post("/record")
def record(body: TraceIn) -> dict:
    """写入一条真实调用轨迹（供后续接入真实 Agent 埋点）。"""
    return record_trace(body.model_dump())


@router.get("/stats")
def stats() -> dict:
    """轨迹与成本统计：总 trace 数、平均耗时、工具成功率、平均 token、总成本。"""
    total = 0
    avg_duration = 0.0
    span_rows: list = []
    try:
        conn = _connect()
        with _db_lock:
            row = conn.execute(
                "SELECT COUNT(*) AS total, COALESCE(AVG(duration_ms),0) AS avg_ms FROM traces"
            ).fetchone()
            span_rows = conn.execute(
                "SELECT spans_json FROM traces ORDER BY id DESC LIMIT 2000"
            ).fetchall()
        total = int(row["total"] or 0)
        avg_duration = round(float(row["avg_ms"] or 0), 1)
    except Exception:  # noqa: BLE001 DB 不可用时回退内存 recorder
        total = len(_records)
        if total:
            avg_duration = round(
                sum(int(r.get("durationMs") or 0) for r in _records) / total, 1
            )
        span_rows = [
            {"spans_json": json.dumps(r.get("spans") or [], ensure_ascii=False)}
            for r in _records
        ]

    model_tokens: list[int] = []
    tool_total = [0]
    tool_ok = [0]
    for r in span_rows:
        try:
            spans = json.loads(r["spans_json"] or "[]")
        except (ValueError, TypeError):
            continue
        _collect_span_metrics(spans, model_tokens, tool_total, tool_ok)

    tool_calls = tool_total[0]
    tool_success_rate = round(tool_ok[0] / tool_calls, 4) if tool_calls else None

    # token 与成本：优先取 token 计量库（全量），缺失时用轨迹 span 估算
    token_source = "trace"
    total_tokens = sum(model_tokens)
    avg_tokens = round(total_tokens / len(model_tokens), 1) if model_tokens else 0.0
    total_cost = 0.0
    try:
        from meter_kb.token_meter import get_store

        store = get_store()
        if store is not None:
            summary = store.cost_summary()
            token_source = "token"
            total_tokens = int(summary.get("totalTokens", 0))
            calls = int(summary.get("calls") or 0)
            avg_tokens = round(total_tokens / calls, 1) if calls else 0.0
            total_cost = float(summary.get("cost", 0.0))
    except Exception:  # noqa: BLE001 计量库不可用则回退轨迹估算
        pass

    return {
        "traceCount": total,
        "avgDurationMs": avg_duration,
        "toolCalls": tool_calls,
        "toolSuccessRate": tool_success_rate,
        "avgTokens": avg_tokens,
        "totalTokens": total_tokens,
        "totalCost": round(total_cost, 6),
        "totalCostText": format_cost(total_cost),
        "source": token_source,
    }