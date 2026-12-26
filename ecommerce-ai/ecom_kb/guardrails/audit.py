"""审计：每次工具调用决策追加写 ``data/guardrails/audit.jsonl``（纯标准库）。

设计要点：
  · 审计失败绝不影响主流程：``record()`` 全程 try/except 吞掉异常；
  · 参数落盘前脱敏：手机号 / 邮箱按值脱敏，``api_key`` / ``token`` / ``password``
    一类键名整值替换为 ``***``，避免密钥与个人信息进日志；
  · 追加写 + 线程锁，多线程 / 多进程并发下不产生半行。
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

# 审计目录：默认 ecommerce-ai/data/guardrails，可用 GUARDRAILS_DIR 覆盖（容器内挂载用）
GUARD_DIR = Path(
    os.environ.get("GUARDRAILS_DIR")
    or Path(__file__).resolve().parents[2] / "data" / "guardrails"
)
AUDIT_LOG = GUARD_DIR / "audit.jsonl"

_LOCK = threading.Lock()

# 手机号：13812345678 -> 138****5678
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
# 邮箱：zhangsan@example.com -> z***@example.com
_EMAIL_RE = re.compile(r"([\w.+-])[\w.+-]*(@[\w-]+\.[\w.-]+)")
# 键名命中即整值打码（小写包含匹配）
_SENSITIVE_KEYS = (
    "api_key",
    "apikey",
    "api-key",
    "token",
    "password",
    "passwd",
    "secret",
    "authorization",
)


def mask_text(value: str) -> str:
    """字符串值脱敏：手机号与邮箱打码，其余原样返回。"""
    if not isinstance(value, str) or not value:
        return value
    text = _PHONE_RE.sub(r"\1****\2", value)
    return _EMAIL_RE.sub(r"\1***\2", text)


def _is_sensitive_key(key) -> bool:
    low = str(key).lower()
    return any(field in low for field in _SENSITIVE_KEYS)


def mask_args(args) -> dict:
    """参数脱敏：敏感键整值打码，字符串值做手机号 / 邮箱打码，嵌套结构递归处理。"""
    def _walk(node):
        if isinstance(node, dict):
            return {
                key: ("***" if _is_sensitive_key(key) else _walk(val))
                for key, val in node.items()
            }
        if isinstance(node, (list, tuple)):
            return [_walk(item) for item in node]
        if isinstance(node, str):
            return mask_text(node)
        return node

    return _walk(dict(args)) if isinstance(args, dict) else {}


def _now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def record(
    tool_name: str,
    actor: str,
    role: str,
    allowed: bool,
    level: str,
    reason: str,
    ticket_id: str | None = None,
    args=None,
    latency_ms: int = 0,
    detail: str = "",
) -> None:
    """追加一条审计记录；任何异常都被吞掉，不影响主流程。"""
    try:
        entry = {
            "time": _now_text(),
            "actor": str(actor or "system"),
            "role": str(role or "USER"),
            "tool": str(tool_name or ""),
            "allowed": bool(allowed),
            "level": str(level or ""),
            "reason": str(reason or ""),
            "ticket_id": ticket_id or None,
            "args": mask_args(args),
            "latency_ms": int(latency_ms),
            "detail": detail,
        }
        AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with AUDIT_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 审计绝不影响主流程
        pass


def recent(limit: int = 100, tool: str | None = None, actor: str | None = None) -> list[dict]:
    """读取最近审计记录（按工具 / 操作者过滤），返回按时间正序的列表。"""
    if not AUDIT_LOG.exists():
        return []
    try:
        with _LOCK:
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
        except Exception:  # noqa: BLE001 坏行跳过
            continue
        if tool and rec.get("tool") != tool:
            continue
        if actor and rec.get("actor") != actor:
            continue
        items.append(rec)
    if limit and limit > 0:
        items = items[-limit:]
    return items