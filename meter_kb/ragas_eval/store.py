"""评测历史持久化：sqlite3 存储 runs / run_cases / datasets，支持趋势对比。

数据库路径取 config.EVAL_HISTORY_DB（缺省 data/eval/history.db）。
run dict 由调用方 runner 组装，本模块只负责按契约存取与反序列化。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .. import config as _config


def _eval_dir() -> Path:
    """评测根目录，读取配置并兜底。"""
    value = getattr(_config, "EVAL_DIR", None)
    return Path(value) if value else Path("data/eval")


def _db_path() -> Path:
    """历史库文件路径。"""
    value = getattr(_config, "EVAL_HISTORY_DB", None)
    return Path(value) if value else _eval_dir() / "history.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    dataset_id TEXT,
    dataset_name TEXT,
    dataset_version TEXT,
    mode TEXT,
    k INTEGER,
    ragas_version TEXT,
    case_count INTEGER,
    passed INTEGER,
    pass_rate REAL,
    metrics_json TEXT,
    gate_json TEXT,
    duration_ms INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS run_cases (
    run_id TEXT,
    case_id TEXT,
    group_name TEXT,
    passed INTEGER,
    latency_ms INTEGER,
    scores_json TEXT,
    error TEXT,
    PRIMARY KEY (run_id, case_id)
);
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT,
    name TEXT,
    version TEXT,
    case_count INTEGER,
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (id, version)
);
"""


def _connect() -> sqlite3.Connection:
    """建连并确保父目录与三张表存在；WAL 提升并发读。"""
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(_SCHEMA)
    return conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# 写入
# --------------------------------------------------------------------------- #
def save_run(run: dict) -> str:
    """落库一次评测：写 runs 主表 + run_cases 明细，返回 runId。"""
    dataset = run.get("dataset") or {}
    summary = run.get("summary") or {}
    gate = run.get("gate") or {}
    cases = run.get("cases") or []
    run_id = run.get("runId") or uuid.uuid4().hex

    row = (
        run_id,
        dataset.get("id"),
        dataset.get("name"),
        dataset.get("version"),
        run.get("mode"),
        run.get("k"),
        run.get("ragasVersion"),
        dataset.get("caseCount", len(cases)),
        summary.get("passed"),
        summary.get("passRate"),
        json.dumps(summary, ensure_ascii=False),
        json.dumps(gate, ensure_ascii=False),
        run.get("durationMs") or 0,
        run.get("createdAt") or _now_iso(),
    )
    case_rows = [
        (
            run_id,
            c.get("id"),
            c.get("group"),
            int(bool(c.get("passed"))),
            c.get("latencyMs") or 0,
            json.dumps(c.get("scores") or {}, ensure_ascii=False),
            c.get("errorMsg"),
        )
        for c in cases
    ]

    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (id, dataset_id, dataset_name, dataset_version, "
                "mode, k, ragas_version, case_count, passed, pass_rate, metrics_json, gate_json, "
                "duration_ms, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                row,
            )
            # 同 runId 重存时先清旧明细，避免残留已删除用例
            conn.execute("DELETE FROM run_cases WHERE run_id = ?", (run_id,))
            conn.executemany(
                "INSERT OR REPLACE INTO run_cases (run_id, case_id, group_name, passed, "
                "latency_ms, scores_json, error) VALUES (?,?,?,?,?,?,?)",
                case_rows,
            )
    finally:
        conn.close()
    return run_id


def upsert_dataset_meta(ds) -> None:
    """同步数据集元信息到 datasets 表（供历史检索，不存用例正文）。"""
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO datasets (id, name, version, case_count, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?)",
                (ds.id, ds.name, ds.version, len(ds.cases), ds.created_at, ds.updated_at),
            )
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# 查询
# --------------------------------------------------------------------------- #
def list_runs(dataset_id: str | None = None, limit: int = 50) -> list[dict]:
    """列出历史 run（可按数据集过滤），按创建时间倒序。"""
    conn = _connect()
    try:
        sql = "SELECT * FROM runs"
        params: list = []
        if dataset_id:
            sql += " WHERE dataset_id = ?"
            params.append(dataset_id)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def get_run(run_id: str) -> dict | None:
    """读取单次 run：还原 summary / gate，并拼回 cases 明细。"""
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        r = dict(row)

        summary = json.loads(r.pop("metrics_json") or "{}")
        gate = json.loads(r.pop("gate_json") or "{}")

        cases = []
        for c in conn.execute(
            "SELECT * FROM run_cases WHERE run_id = ? ORDER BY rowid ASC", (run_id,)
        ).fetchall():
            cd = dict(c)
            cases.append(
                {
                    "id": cd.get("case_id"),
                    "group": cd.get("group_name"),
                    "passed": bool(cd.get("passed")),
                    "latencyMs": cd.get("latency_ms") or 0,
                    "scores": json.loads(cd.get("scores_json") or "{}"),
                    "errorMsg": cd.get("error"),
                }
            )

        return {
            "runId": r.get("id"),
            "dataset": {
                "id": r.get("dataset_id"),
                "name": r.get("dataset_name"),
                "version": r.get("dataset_version"),
            },
            "mode": r.get("mode"),
            "k": r.get("k"),
            "ragasVersion": r.get("ragas_version"),
            "createdAt": r.get("created_at"),
            "durationMs": r.get("duration_ms") or 0,
            "caseCount": r.get("case_count"),
            "passed": r.get("passed"),
            "passRate": r.get("pass_rate"),
            "summary": summary,
            "gate": gate,
            "cases": cases,
        }
    finally:
        conn.close()


def latest_run(dataset_id: str) -> dict | None:
    """取某数据集最近一次 run。"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id FROM runs WHERE dataset_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (dataset_id,),
        ).fetchone()
        return get_run(row["id"]) if row else None
    finally:
        conn.close()


def compare_runs(run_ids: list[str]) -> dict:
    """多 run 趋势对比：metrics 为各指标逐 run 取值；deltas 为相对首个 run 的差值。"""
    runs = [get_run(rid) for rid in run_ids]
    runs = [r for r in runs if r]

    metric_names: list[str] = []
    for r in runs:
        for m in (r.get("summary") or {}).get("avg", {}):
            if m not in metric_names:
                metric_names.append(m)

    metrics = {m: {} for m in metric_names}
    for r in runs:
        avg = (r.get("summary") or {}).get("avg", {})
        for m in metric_names:
            if m in avg:
                metrics[m][r["runId"]] = avg[m]

    deltas = {m: {} for m in metric_names}
    if runs:
        base_avg = (runs[0].get("summary") or {}).get("avg", {})
        for r in runs[1:]:
            avg = (r.get("summary") or {}).get("avg", {})
            for m in metric_names:
                if m in avg and m in base_avg:
                    deltas[m][r["runId"]] = round(avg[m] - base_avg[m], 4)

    return {"runIds": [r["runId"] for r in runs], "metrics": metrics, "deltas": deltas}


def prune_runs(keep: int = 200) -> int:
    """每个 dataset 仅保留最近 keep 条 run，连带清理孤儿明细，返回删除条数。"""
    conn = _connect()
    deleted = 0
    try:
        with conn:
            ds_ids = [
                r["dataset_id"]
                for r in conn.execute("SELECT DISTINCT dataset_id FROM runs").fetchall()
            ]
            for ds_id in ds_ids:
                keep_ids = [
                    r["id"]
                    for r in conn.execute(
                        "SELECT id FROM runs WHERE dataset_id = ? "
                        "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                        (ds_id, keep),
                    ).fetchall()
                ]
                if not keep_ids:
                    continue
                placeholders = ",".join("?" * len(keep_ids))
                cur = conn.execute(
                    f"DELETE FROM runs WHERE dataset_id = ? AND id NOT IN ({placeholders})",
                    [ds_id, *keep_ids],
                )
                deleted += cur.rowcount
            conn.execute("DELETE FROM run_cases WHERE run_id NOT IN (SELECT id FROM runs)")
    finally:
        conn.close()
    return deleted
