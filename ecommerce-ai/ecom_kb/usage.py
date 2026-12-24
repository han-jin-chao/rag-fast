"""Token 用量采集与汇总（进程内内存存储）。

设计：
  · llm.py 的 LLM 调用回调把每次调用的 prompt / completion tokens 写入本模块；
  · service/routers/usage.py 通过 summary() 暴露「按模型 / 会话」汇总；
  · chat.py 在 SSE done 事件里用 since(start) 回传本次请求窗口内的用量。

存储为进程内环形缓冲（默认上限 5000 条），重启即清空；不引入外部依赖。
"""

from __future__ import annotations

import threading
import time

# 环形缓冲上限：只保留最近 N 条，避免内存无限增长
_MAX_RECORDS = 5000

_lock = threading.RLock()
_records: list[dict] = []


def record(model: str, prompt_tokens: int = 0, completion_tokens: int = 0,
           session: str = "", scene: str = "chat") -> dict:
    """记录一次 LLM 调用的 token 用量，返回写入的记录。"""
    row = {
        "ts": time.time(),
        "model": str(model or "unknown"),
        "promptTokens": int(prompt_tokens or 0),
        "completionTokens": int(completion_tokens or 0),
        "session": str(session or "default"),
        "scene": str(scene or "chat"),
    }
    with _lock:
        _records.append(row)
        if len(_records) > _MAX_RECORDS:
            del _records[: len(_records) - _MAX_RECORDS]
    return row


def _aggregate(rows: list[dict]) -> dict:
    """把记录列表聚合成 {byModel, bySession, inputTokens, outputTokens, totalTokens, recordCount}。"""
    by_model: dict[str, dict] = {}
    by_session: dict[str, dict] = {}
    input_tokens = 0
    output_tokens = 0
    for r in rows:
        prompt = int(r.get("promptTokens") or 0)
        completion = int(r.get("completionTokens") or 0)
        input_tokens += prompt
        output_tokens += completion
        for key, bucket in ((r.get("model"), by_model), (r.get("session"), by_session)):
            item = bucket.setdefault(key, {
                "name": key, "inputTokens": 0, "outputTokens": 0,
                "totalTokens": 0, "calls": 0,
            })
            item["inputTokens"] += prompt
            item["outputTokens"] += completion
            item["totalTokens"] += prompt + completion
            item["calls"] += 1

    def _sorted(bucket: dict) -> list[dict]:
        return sorted(bucket.values(), key=lambda x: x["totalTokens"], reverse=True)

    return {
        "byModel": _sorted(by_model),
        "bySession": _sorted(by_session),
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "totalTokens": input_tokens + output_tokens,
        "recordCount": len(rows),
    }


def summary() -> dict:
    """返回全量 token 用量汇总（按模型 / 会话）。"""
    with _lock:
        rows = list(_records)
    data = _aggregate(rows)
    data["service"] = "ecommerce-ai"
    data["generatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return data


def since(ts: float) -> dict:
    """返回 ts 之后记录的用量汇总（供单次请求窗口统计）。"""
    with _lock:
        rows = [r for r in _records if r["ts"] >= ts]
    return _aggregate(rows)


def recent(limit: int = 50) -> list[dict]:
    """返回最近 N 条原始记录（倒序）。"""
    with _lock:
        return list(reversed(_records[-limit:]))


def reset() -> int:
    """清空记录，返回被清空的条数。"""
    with _lock:
        n = len(_records)
        _records.clear()
    return n


__all__ = ["record", "summary", "since", "recent", "reset"]