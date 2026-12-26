"""敏感操作二次验证：审批单创建、审批与核验（JSONL 落盘 + 线程锁）。

审批单以「追加事件」方式记录：同一 ticket_id 可能有多条记录（pending→approved），
读取时取该 ticket_id 的最后一条为准。
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

GUARD_DIR = Path(__file__).resolve().parents[2] / "data" / "guardrails"
APPROVAL_LOG = GUARD_DIR / "approvals.jsonl"
DEFAULT_TTL_SECONDS = 600  # 默认 10 分钟过期

_lock = threading.RLock()


def hash_args(args) -> str:
    """参数指纹：sha256 前 16 位，避免把敏感参数明文落盘。"""
    try:
        raw = json.dumps(args or {}, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001
        raw = str(args)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ApprovalTicket:
    ticket_id: str
    tool_name: str
    args_hash: str
    actor: str
    reason: str = ""
    created_at: str = ""
    expires_at: str = ""
    status: str = "pending"  # pending / approved / rejected / expired

    def to_dict(self) -> dict:
        return asdict(self)


def _actor(ctx) -> str:
    return str(getattr(ctx, "actor", "") or "system")


def _role(ctx) -> str:
    return str(getattr(ctx, "role", "") or "USER").upper()


def _append(ticket: ApprovalTicket) -> None:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        with APPROVAL_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ticket.to_dict(), ensure_ascii=False) + "\n")


def _iter_records():
    """按行读取审批事件；文件缺失或损坏行跳过。"""
    if not APPROVAL_LOG.exists():
        return
    try:
        with _lock:
            lines = APPROVAL_LOG.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001
        return
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except Exception:  # noqa: BLE001
            continue


def _latest(ticket_id: str) -> ApprovalTicket | None:
    fields = (
        "ticket_id",
        "tool_name",
        "args_hash",
        "actor",
        "reason",
        "created_at",
        "expires_at",
        "status",
    )
    found = None
    for rec in _iter_records():
        if rec.get("ticket_id") == ticket_id:
            found = rec
    if not found:
        return None
    return ApprovalTicket(**{k: found.get(k, "") for k in fields})


def _is_expired(ticket: ApprovalTicket) -> bool:
    if not ticket.expires_at:
        return False
    try:
        return _now() > datetime.fromisoformat(ticket.expires_at)
    except Exception:  # noqa: BLE001
        return False


def create_ticket(tool_name: str, args, ctx, reason: str = "") -> ApprovalTicket:
    """创建审批单并落盘，返回票据。"""
    created = _now()
    ticket = ApprovalTicket(
        ticket_id=uuid.uuid4().hex,
        tool_name=tool_name,
        args_hash=hash_args(args),
        actor=_actor(ctx),
        reason=reason or "",
        created_at=_iso(created),
        expires_at=_iso(created + timedelta(seconds=DEFAULT_TTL_SECONDS)),
        status="pending",
    )
    _append(ticket)
    return ticket


def approve_ticket(ticket_id: str, approver_ctx) -> ApprovalTicket:
    """审批指定审批单：审批人须为 ADMIN/REVIEWER；过期或已处理的单子不可再批。"""
    rec = _latest(ticket_id)
    if rec is None:
        raise KeyError(f"审批单不存在：{ticket_id}")
    role = _role(approver_ctx)
    is_admin = bool(getattr(approver_ctx, "is_admin", False)) or role == "ADMIN"
    if not (is_admin or role == "REVIEWER"):
        raise PermissionError("仅 ADMIN 或 REVIEWER 可审批")
    if rec.status != "pending":
        return rec
    if _is_expired(rec):
        updated = replace(rec, status="expired")
        _append(updated)
        return updated
    updated = replace(rec, status="approved")
    _append(updated)
    return updated


def get_ticket(ticket_id: str) -> ApprovalTicket | None:
    """读取审批单当前状态（供 MCP 等外部调用方核验，不改变状态）。"""
    return _latest(ticket_id)


def list_tickets(status: str | None = None, tool: str | None = None,
                 actor: str | None = None, limit: int = 100,
                 offset: int = 0) -> dict:
    """按当前状态列出审批单：同一 ticket_id 取最后一条事件，按创建时间倒序。

    返回 {"items": [...], "total": n, "limit": limit, "offset": offset}。
    """
    latest: dict[str, dict] = {}
    for rec in _iter_records():
        tid = rec.get("ticket_id")
        if tid:
            latest[tid] = rec
    rows = list(latest.values())
    rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    if status:
        rows = [r for r in rows if r.get("status") == status]
    if tool:
        rows = [r for r in rows if (r.get("tool_name") or "") == tool]
    if actor:
        rows = [r for r in rows if (r.get("actor") or "") == actor]
    total = len(rows)
    return {
        "items": rows[offset: offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def verify_ticket(ticket_id: str, ctx=None) -> bool:
    """核验审批单：存在、已批准且未过期才通过。"""
    if not ticket_id:
        return False
    rec = _latest(ticket_id)
    if rec is None or rec.status != "approved":
        return False
    return not _is_expired(rec)
