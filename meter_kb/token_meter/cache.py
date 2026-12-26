"""语义缓存：相同/高度相似问题复用已生成答案，命中不消耗 LLM token。

SQLite 存储问题+答案+向量，命中策略：
  1) 归一化问题精确命中（零成本）
  2) 否则对最近若干条按 embedding 余弦相似度匹配（> 阈值即命中）
缓存由 rag_direct 调用，embed_fn 由调用方注入，避免内核反向依赖 llm。
"""

import json
import math
import os
import re
import sqlite3
import threading
import time

from ..config import TOKEN_METER

_PUNCT = re.compile(r"[\s，。！？、；：,.!?;:~`\"'（）()【】\[\]]+")


def normalize_question(q: str) -> str:
    return _PUNCT.sub("", (q or "")).lower()


class AnswerCache:
    def __init__(self, db_path: str, embed_fn, max_candidates: int = 60):
        self.db_path = db_path
        self.embed_fn = embed_fn
        self.max_candidates = int(max_candidates)
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS answer_cache ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, q_norm TEXT NOT NULL, question TEXT NOT NULL, "
            "answer TEXT NOT NULL, vec TEXT NOT NULL, created_at REAL NOT NULL, hits INTEGER NOT NULL DEFAULT 0)"
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_cache_qnorm ON answer_cache(q_norm)")
        self.conn.commit()

    @staticmethod
    def _cosine(a, b) -> float:
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return dot / (na * nb) if na and nb else 0.0

    def _ttl(self) -> float:
        """缓存有效期（秒）；<=0 表示永不过期，保留旧行为。"""
        try:
            return float(TOKEN_METER.get("cache_ttl") or 0)
        except (TypeError, ValueError):
            return 0.0

    def _cutoff(self) -> float:
        ttl = self._ttl()
        return (time.time() - ttl) if ttl > 0 else 0.0

    def get(self, question: str) -> tuple[str, float] | None:
        if not self.embed_fn or not TOKEN_METER.get("cache_enabled"):
            return None
        norm = normalize_question(question)
        cutoff = self._cutoff()
        with self._lock:
            row = self.conn.execute(
                "SELECT answer FROM answer_cache "
                "WHERE q_norm=? AND created_at>=? ORDER BY id DESC LIMIT 1",
                (norm, cutoff),
            ).fetchone()
            if row:
                self.conn.execute(
                    "UPDATE answer_cache SET hits=hits+1 WHERE q_norm=?", (norm,)
                )
                self.conn.commit()
                return row[0], 1.0
            rows = self.conn.execute(
                "SELECT answer, vec FROM answer_cache WHERE created_at>=? "
                "ORDER BY id DESC LIMIT ?",
                (cutoff, self.max_candidates),
            ).fetchall()
        threshold = float(TOKEN_METER.get("cache_similarity"))
        try:
            vec = self.embed_fn(question)
        except Exception:  # noqa: BLE001 embedding 不可用则只做精确匹配
            return None
        best, best_score = None, 0.0
        for answer, vec_json in rows:
            try:
                score = self._cosine(vec, json.loads(vec_json))
            except Exception:  # noqa: BLE001
                continue
            if score > best_score:
                best, best_score = answer, score
        if best is not None and best_score >= threshold:
            return best, best_score
        return None

    def put(self, question: str, answer: str) -> None:
        if not self.embed_fn or not TOKEN_METER.get("cache_enabled"):
            return
        try:
            vec = self.embed_fn(question)
        except Exception:  # noqa: BLE001
            return
        with self._lock:
            self.conn.execute(
                "INSERT INTO answer_cache(q_norm,question,answer,vec,created_at,hits) VALUES(?,?,?,?,?,0)",
                (normalize_question(question), question, answer, json.dumps(vec), time.time()),
            )
            self.conn.commit()

    def stats(self) -> dict:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(hits),0) FROM answer_cache"
            ).fetchone()
        return {"entries": row[0], "hits": row[1]}
