"""审批单：高风险工具二次确认的签发票据与一次性核验（纯标准库）。

要点：
  · 审批单绑定「工具名 + 参数 sha256 指纹」，杜绝「批 A 参数、执行 B 参数」；
  · TTL 默认 10 分钟，过期即失效；
  · 一次性消费：核验通过即写 consumed 事件，同一单不能重放；
  · 追加事件模型（pending → consumed / expired），同一 ticket_id 取最后一条为准。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_TTL_SECONDS = 600  # 默认 10 分钟过期

GUARD_DIR = Path(
    os.environ.get("GUARDRAILS_DIR")
    or Path(__file__).resolve().parents[2] / "data" / "guardrails"
)
APPROVAL_LOG = GUARD_DIR / "approvals.jsonl"

_LOCK = threading.RLock()


def hash_args(args) -> str:
    """参数指纹：规范化 JSON（键排序 + 中文不转义）后取 sha256 全量摘要。"""
    try:
        raw = json.dumps(args or {}, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001 不可序列化时退化为 str
        raw = str(args)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _append(record: dict) -> None:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with APPROVAL_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _iter_records():
    """按行读取审批事件；文件缺失或坏行跳过。"""
    if not APPROVAL_LOG.exists():
        return
    try:
        with _LOCK:
            lines = APPROVAL_LOG.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001
        return
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(rec, dict):
            yield rec


def _latest(ticket_id: str) -> dict | None:
    found = None
    for rec in _iter_records():
        if rec.get("ticket_id") == ticket_id:
            found = rec
    return found


def _is_expired(record: dict) -> bool:
    raw = record.get("expires_at") or ""
    if not raw:
        return False
    try:
        return _now() > datetime.fromisoformat(raw)
    except Exception:  # noqa: BLE001 时间格式损坏视为不过期（保守放行给后续指纹校验）
        return False


def create_ticket(tool_name: str, args, actor: str) -> str:
    """签发审批单并落盘，返回 ticket_id（绑定工具名与参数指纹）。"""
    created = _now()
    ticket_id = uuid.uuid4().hex
    _append(
        {
            "ticket_id": ticket_id,
            "tool_name": str(tool_name or ""),
            "args_hash": hash_args(args),
            "actor": str(actor or "system"),
            "created_at": _iso(created),
            "expires_at": _iso(created + timedelta(seconds=DEFAULT_TTL_SECONDS)),
            "status": "pending",
        }
    )
    return ticket_id


def consume_ticket(ticket_id: str, tool_name: str, args) -> tuple[bool, str]:
    """核验并消费审批单，返回 (是否通过, 失败原因)。

    通过条件依次为：存在 → 未被消费 → 未过期 → 工具名一致 → 参数指纹一致。
    """
    tid = str(ticket_id or "").strip()
    if not tid:
        return False, "缺少审批单号"
    record = _latest(tid)
    if record is None:
        return False, f"审批单 {tid[:8]} 不存在"
    status = str(record.get("status") or "pending")
    if status == "consumed":
        return False, "审批单已被使用（一次性，防重放）"
    if status == "expired" or _is_expired(record):
        if status != "expired":
            _append({**record, "status": "expired", "closed_at": _iso(_now())})
        return False, "审批单已过期（TTL 10 分钟）"
    if str(record.get("tool_name") or "") != str(tool_name or ""):
        return False, (
            f"审批单绑定工具 {record.get('tool_name')}，与本次 {tool_name} 不一致"
        )
    if str(record.get("args_hash") or "") != hash_args(args):
        return False, "审批单参数指纹与本次调用不一致（防参数替换）"
    _append({**record, "status": "consumed", "consumed_at": _iso(_now())})
    return True, ""