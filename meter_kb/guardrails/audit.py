"""审计：记录每次工具调用的 guardrails 决策（JSONL）。

审计失败绝不影响主流程：record_audit 全程 try/except 吞掉异常。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

GUARD_DIR = Path(__file__).resolve().parents[2] / "data" / "guardrails"
AUDIT_LOG = GUARD_DIR / "audit.jsonl"

_lock = threading.Lock()


def _actor(ctx) -> str:
    return str(getattr(ctx, "actor", "") or "system")


def _role(ctx) -> str:
    return str(getattr(ctx, "role", "") or "USER")


def _tenant(ctx) -> str:
    return str(getattr(ctx, "tenant", "") or "")


def record_audit(tool_name: str, ctx, decision, latency_ms: int = 0, detail: str = "") -> None:
    """追加一条审计记录；任何异常都被吞掉，不影响主流程。"""
    try:
        entry = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "actor": _actor(ctx),
            "role": _role(ctx),
            "tenant": _tenant(ctx),
            "tool": tool_name,
            "allowed": bool(getattr(decision, "allowed", False)),
            "level": str(getattr(decision, "level", "") or ""),
            "reason": str(getattr(decision, "reason", "") or ""),
            "scope": getattr(decision, "scope_applied", None) or {},
            "ticket_id": getattr(decision, "ticket_id", None),
            "latency_ms": int(latency_ms),
            "detail": detail,
        }
        GUARD_DIR.mkdir(parents=True, exist_ok=True)
        with _lock:
            with AUDIT_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 审计绝不影响主流程
        pass


def recent_audit(limit: int = 100, tool: str | None = None, actor: str | None = None) -> list[dict]:
    """返回最近 limit 条审计（可按工具 / 操作者过滤），按时间正序。"""
    if not AUDIT_LOG.exists():
        return []
    try:
        with _lock:
            lines = AUDIT_LOG.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001
        return []
    items: list[dict] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if tool and rec.get("tool") != tool:
            continue
        if actor and rec.get("actor") != actor:
            continue
        items.append(rec)
    if limit and limit > 0:
        items = items[-limit:]
    return items
