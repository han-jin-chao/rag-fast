"""Token 用量与配额存储（SQLite / WAL）。

单文件库 data/tokens.db，挂载在 ./data 下持久化；
表：token_usage（明细）+ token_quota（配额与周期已用）。
写多读少，后台批量写入，读接口直接查库。
"""

import collections
import os
import sqlite3
import threading
import time
from typing import Iterable

_SCHEMA = """
CREATE TABLE IF NOT EXISTS token_usage (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              REAL    NOT NULL,
    user_id         TEXT    NOT NULL DEFAULT 'anonymous',
    username        TEXT    NOT NULL DEFAULT '',
    role            TEXT    NOT NULL DEFAULT 'USER',
    department      TEXT    NOT NULL DEFAULT '',
    scene           TEXT    NOT NULL DEFAULT '',
    mode            TEXT    NOT NULL DEFAULT '',
    thread_id       TEXT    NOT NULL DEFAULT '',
    run_id          TEXT    NOT NULL DEFAULT '',
    model           TEXT    NOT NULL DEFAULT '',
    prompt_tokens   INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens    INTEGER NOT NULL DEFAULT 0,
    latency_ms      INTEGER NOT NULL DEFAULT 0,
    cache_hit       INTEGER NOT NULL DEFAULT 0,
    cost            REAL    NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_usage_user_ts ON token_usage(user_id, ts);
CREATE INDEX IF NOT EXISTS idx_usage_ts ON token_usage(ts);
CREATE INDEX IF NOT EXISTS idx_usage_scene ON token_usage(scene);

CREATE TABLE IF NOT EXISTS token_quota (
    user_id     TEXT PRIMARY KEY,
    username    TEXT NOT NULL DEFAULT '',
    quota       INTEGER NOT NULL DEFAULT 0,
    used        INTEGER NOT NULL DEFAULT 0,
    period      TEXT NOT NULL DEFAULT 'month',
    period_key  TEXT NOT NULL DEFAULT '',
    status      INTEGER NOT NULL DEFAULT 1,
    updated_at  REAL NOT NULL DEFAULT 0
);
"""

_local = threading.local()


def _connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


class TokenStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.RLock()
        # 幂等去重集合：有界（LRU 淘汰最旧），受 self._lock 保护
        self._idem_seen: collections.OrderedDict[str, None] = collections.OrderedDict()
        self._idem_max = 10000
        self._conn = _connect(db_path)
        self._conn.executescript(_SCHEMA)
        # 兼容旧库：早期 token_usage 无 cost 列，补列避免写入报错
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(token_usage)")}
        if "cost" not in cols:
            self._conn.execute("ALTER TABLE token_usage ADD COLUMN cost REAL NOT NULL DEFAULT 0")
        self._conn.commit()

    # ---------------- 明细 ----------------
    def insert_many(self, rows: Iterable[dict]) -> int:
        rows = list(rows)
        if not rows:
            return 0
        sql = (
            "INSERT INTO token_usage (ts,user_id,username,role,department,scene,mode,"
            "thread_id,run_id,model,prompt_tokens,completion_tokens,total_tokens,"
            "latency_ms,cache_hit,cost) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        )
        now = time.time()
        with self._lock:
            self._conn.executemany(
                sql,
                [
                    (
                        r.get("ts", now),
                        r.get("user_id", "anonymous"),
                        r.get("username", ""),
                        r.get("role", "USER"),
                        r.get("department", ""),
                        r.get("scene", ""),
                        r.get("mode", ""),
                        r.get("thread_id", ""),
                        r.get("run_id", ""),
                        r.get("model", ""),
                        int(r.get("prompt_tokens", 0) or 0),
                        int(r.get("completion_tokens", 0) or 0),
                        int(r.get("total_tokens", 0) or 0),
                        int(r.get("latency_ms", 0) or 0),
                        1 if r.get("cache_hit") else 0,
                        float(r.get("cost", 0) or 0),
                    )
                    for r in rows
                ],
            )
            self._conn.commit()
        return len(rows)

    def records(self, limit: int = 100, offset: int = 0, user_id: str | None = None,
                scene: str | None = None) -> list[dict]:
        where, args = [], []
        if user_id:
            where.append("user_id=?")
            args.append(user_id)
        if scene:
            where.append("scene=?")
            args.append(scene)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        args += [int(limit), int(offset)]
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM token_usage" + clause + " ORDER BY ts DESC LIMIT ? OFFSET ?",
                args,
            )
            return [dict(r) for r in cur.fetchall()]

    # ---------------- 汇总 ----------------
    def summary(self, user_id: str | None = None, days: int = 30) -> dict:
        since = time.time() - days * 86400
        where, args = ["ts>=?"], [since]
        if user_id:
            where.append("user_id=?")
            args.append(user_id)
        clause = " WHERE " + " AND ".join(where)
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS calls, "
                "COALESCE(SUM(prompt_tokens),0) AS prompt, "
                "COALESCE(SUM(completion_tokens),0) AS completion, "
                "COALESCE(SUM(total_tokens),0) AS total, "
                "COALESCE(SUM(cost),0) AS cost, "
                "COALESCE(SUM(CASE WHEN cache_hit=1 THEN 1 ELSE 0 END),0) AS cache_hits "
                "FROM token_usage" + clause,
                args,
            ).fetchone()
            by_scene = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT scene, COUNT(*) AS calls, SUM(total_tokens) AS tokens "
                    "FROM token_usage" + clause + " GROUP BY scene ORDER BY tokens DESC",
                    args,
                ).fetchall()
            ]
            by_user = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT user_id, username, SUM(total_tokens) AS tokens, COUNT(*) AS calls "
                    "FROM token_usage" + clause + " GROUP BY user_id ORDER BY tokens DESC LIMIT 20",
                    args,
                ).fetchall()
            ]
        return {
            "days": days,
            "calls": row["calls"],
            "promptTokens": row["prompt"],
            "completionTokens": row["completion"],
            "totalTokens": row["total"],
            "cost": round(float(row["cost"]), 6),
            "cacheHits": row["cache_hits"],
            "byScene": by_scene,
            "byUser": by_user,
        }

    def summary_by_run(self, run_id: str) -> dict:
        """按 run_id 汇总单次请求的 token（用于 done 事件回传与配额扣减）。"""
        if not run_id:
            return {"calls": 0, "promptTokens": 0, "completionTokens": 0,
                    "totalTokens": 0, "cost": 0.0, "cacheHits": 0}
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS prompt, "
                "COALESCE(SUM(completion_tokens),0) AS completion, "
                "COALESCE(SUM(total_tokens),0) AS total, "
                "COALESCE(SUM(cost),0) AS cost, "
                "COALESCE(SUM(CASE WHEN cache_hit=1 THEN 1 ELSE 0 END),0) AS cache_hits "
                "FROM token_usage WHERE run_id=?",
                (run_id,),
            ).fetchone()
        return {
            "calls": row["calls"],
            "promptTokens": row["prompt"],
            "completionTokens": row["completion"],
            "totalTokens": row["total"],
            "cost": round(float(row["cost"]), 6),
            "cacheHits": row["cache_hits"],
        }

    def cost_summary(self) -> dict:
        """全量成本与 token 汇总（不分用户 / 时间），供成本看板与 trace 统计聚合。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(cost),0) AS cost, "
                "COALESCE(SUM(total_tokens),0) AS total, "
                "COALESCE(SUM(prompt_tokens),0) AS prompt, "
                "COALESCE(SUM(completion_tokens),0) AS completion, "
                "COUNT(*) AS calls FROM token_usage"
            ).fetchone()
        return {
            "cost": round(float(row["cost"]), 6),
            "totalTokens": int(row["total"]),
            "promptTokens": int(row["prompt"]),
            "completionTokens": int(row["completion"]),
            "calls": int(row["calls"]),
        }

    def daily_series(self, days: int = 30, user_id: str | None = None) -> list[dict]:
        since = time.time() - days * 86400
        where, args = ["ts>=?"], [since]
        if user_id:
            where.append("user_id=?")
            args.append(user_id)
        clause = " WHERE " + " AND ".join(where)
        sql = (
            "SELECT date(ts,'unixepoch','localtime') AS day, "
            "SUM(total_tokens) AS tokens, COUNT(*) AS calls "
            "FROM token_usage" + clause + " GROUP BY day ORDER BY day"
        )
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    # ---------------- 配额 ----------------
    @staticmethod
    def period_key(period: str, now: float | None = None) -> str:
        t = time.localtime(now if now is not None else time.time())
        if period == "day":
            return time.strftime("%Y-%m-%d", t)
        if period == "month":
            return time.strftime("%Y-%m", t)
        return "all"

    def get_quota(self, user_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM token_quota WHERE user_id=?", (user_id,)
            ).fetchone()
            return dict(row) if row else None

    def upsert_quota(self, user_id: str, quota: int, username: str = "",
                     period: str = "month", status: int = 1) -> dict:
        now = time.time()
        key = self.period_key(period, now)
        with self._lock:
            self._conn.execute(
                "INSERT INTO token_quota(user_id,username,quota,used,period,period_key,status,updated_at) "
                "VALUES(?,?,?,0,?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, quota=excluded.quota, "
                "period=excluded.period, status=excluded.status, updated_at=excluded.updated_at",
                (user_id, username, int(quota), period, key, int(status), now),
            )
            self._conn.commit()
            return self.get_quota(user_id)

    def list_quotas(self) -> list[dict]:
        with self._lock:
            return [
                dict(r)
                for r in self._conn.execute(
                    "SELECT * FROM token_quota ORDER BY updated_at DESC"
                ).fetchall()
            ]

    def reset_used(self, user_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE token_quota SET used=0, updated_at=? WHERE user_id=?",
                (time.time(), user_id),
            )
            self._conn.commit()

    def consume(self, user_id: str, tokens: int, period: str, quota: int,
                username: str = "", enable: bool = False,
                idempotency_key: str = "") -> dict:
        """校验并累加已用；周期切换时自动清零。enable=False 时只累加不拦截。

        idempotency_key 非空时按实例内 LRU 去重：同一 key 重复调用只累加一次，
        命中则直接返回当前状态，用于抵御上游重试 / 回调重复投递。
        """
        now = time.time()
        key = self.period_key(period, now)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM token_quota WHERE user_id=?", (user_id,)
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO token_quota(user_id,username,quota,used,period,period_key,status,updated_at) "
                    "VALUES(?,?,?,?,?, ?,1,?)",
                    (user_id, username, int(quota), 0, period, key, now),
                )
                row = self._conn.execute(
                    "SELECT * FROM token_quota WHERE user_id=?", (user_id,)
                ).fetchone()
            used = row["used"]
            if row["period_key"] != key:
                used = 0  # 新周期，已用清零
            duplicate = False
            if idempotency_key:
                if idempotency_key in self._idem_seen:
                    self._idem_seen.move_to_end(idempotency_key)
                    duplicate = True
                else:
                    self._idem_seen[idempotency_key] = None
                    while len(self._idem_seen) > self._idem_max:
                        self._idem_seen.popitem(last=False)  # 淘汰最旧项
            if not duplicate:
                used += int(tokens)
                self._conn.execute(
                    "UPDATE token_quota SET used=?, period_key=?, updated_at=? WHERE user_id=?",
                    (used, key, now, user_id),
                )
                self._conn.commit()
            limit = int(row["quota"] or quota)
            allowed = (not enable) or used <= limit
            return {
                "allowed": allowed,
                "userId": user_id,
                "quota": limit,
                "used": used,
                "remaining": max(limit - used, 0),
                "period": period,
                "periodKey": key,
                "exceeded": enable and used > limit,
            }
