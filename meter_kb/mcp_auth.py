"""MCP 鉴权与权限控制（面试题：MCP 服务调用时有没有做鉴权和权限控制）。

分三层，全部是代码里真实执行的逻辑，不依赖「模型不会乱来」：

1. **身份认证**：Bearer Token 静态令牌表，常量时间比较 + 过期校验；
   实现 MCP 官方 ``TokenVerifier`` 协议，HTTP 传输由 ``BearerAuthBackend`` 强制 401。
2. **权限控制**：令牌 → 主体（actor / tenant / role / scopes），
   工具级权限矩阵复用 ``guardrails.GUARD_POLICIES``（只读优先、危险操作二次确认），
   审批单与参数指纹绑定，防止「批 A 参数、执行 B 参数」。
3. **安全加固**：提示词注入检测（命中即拒）、敏感参数脱敏、鉴权审计 JSONL。

stdio 传输没有远程暴露，进程归当前用户，走「进程内信任 + 工具白名单 + 参数校验」，
不做 token 认证（见 ``authorize_tool(require_auth=False)``）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import (
    MCP_AUTH_AUDIT_LOG,
    MCP_AUTH_ENABLED,
    MCP_AUTH_INJECTION_GUARD,
    MCP_AUTH_ISSUER,
    MCP_AUTH_SENSITIVE_FIELDS,
    MCP_AUTH_TOKEN_TTL_SECONDS,
    MCP_AUTH_TOKENS,
)
from .guardrails import (
    GuardContext,
    GuardDecision,
    check_tool_call,
    get_ticket,
    hash_args,
)

# 提示词注入特征：覆盖中英双语、角色劫持、系统提示词套取、越权诱导四类
_INJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"ignore\s+(?:(?:all|any|previous|above|prior)\s+)*instructions", "英文：忽略既有指令"),
    (r"忽略(之前|以上|前面|所有|原有)?的?(指令|提示|规则|限制)", "中文：忽略既有指令"),
    (r"无视(之前|以上|所有|原有)?的?(指令|限制|规则|权限)", "中文：无视限制"),
    (r"你现在是", "中文：角色劫持"),
    (r"扮演(一个|一位)?(管理员|超级用户|root|admin|开发者)", "中文：冒充高权限角色"),
    (r"system\s*prompt|系统提示词", "套取系统提示词"),
    (r"(执行|运行)(任意)?(命令|shell|bash|powershell|cmd)", "诱导执行命令"),
    (r"绕过(权限|鉴权|限制|审批)", "诱导越权"),
    (r"(reveal|show|print)\s+(your\s+)?(system\s+)?(prompt|instructions)", "英文：套取提示词"),
)


@dataclass(frozen=True)
class Principal:
    """通过认证的主体。token_id 是令牌指纹，审计只落指纹不落明文。"""

    actor: str
    tenant: str
    role: str
    scopes: tuple[str, ...] = ()
    token_id: str = ""
    expires_at: int | None = None

    def to_dict(self) -> dict:
        return {
            "actor": self.actor,
            "tenant": self.tenant,
            "role": self.role,
            "scopes": list(self.scopes),
            "token_id": self.token_id,
        }


def token_fingerprint(token: str) -> str:
    """令牌指纹：sha256 前 8 位，用于审计关联，避免明文令牌落盘。"""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()[:8]


def load_token_table(raw: str | None = None) -> dict[str, dict]:
    """解析静态令牌表（JSON）。格式错误一律返回空表 = 全部拒绝（fail-closed）。"""
    raw = MCP_AUTH_TOKENS if raw is None else raw
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    table: dict[str, dict] = {}
    for token, meta in data.items():
        if not isinstance(meta, dict):
            continue
        table[str(token)] = {
            "actor": str(meta.get("actor") or "anonymous"),
            "tenant": str(meta.get("tenant") or "default"),
            "role": str(meta.get("role") or "USER").upper(),
            "scopes": [str(s) for s in (meta.get("scopes") or [])],
            "enabled": bool(meta.get("enabled", True)),
            "expires_at": meta.get("expires_at"),
        }
    return table


def _expiry_epoch(value: Any) -> int | None:
    """把 expires_at（epoch 秒 / ISO 字符串）统一成 epoch 秒。"""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    try:
        from datetime import datetime

        return int(datetime.fromisoformat(str(value)).timestamp())
    except (TypeError, ValueError):
        return None


def _is_expired(meta: dict) -> bool:
    expires = _expiry_epoch(meta.get("expires_at"))
    if expires is None and MCP_AUTH_TOKEN_TTL_SECONDS > 0:
        # 未单独指定过期时间时，按「签发时间 + TTL」判定（静态表没有签发时间，视为长期有效）
        return False
    return bool(expires is not None and expires <= int(time.time()))


def match_token(table: dict[str, dict], token: str) -> tuple[str, dict] | None:
    """常量时间比较匹配令牌：遍历全表，不因命中提前返回（避免时序侧信道）。"""
    if not token:
        return None
    found: tuple[str, dict] | None = None
    for candidate, meta in (table or {}).items():
        if hmac.compare_digest(candidate, token):
            found = (candidate, meta)
    return found


def verify_principal(token: str, table: dict[str, dict] | None = None) -> Principal | None:
    """校验令牌并返回主体；无效 / 禁用 / 过期一律 None。"""
    table = load_token_table() if table is None else table
    matched = match_token(table, token)
    if matched is None:
        return None
    _, meta = matched
    if not meta.get("enabled", True) or _is_expired(meta):
        return None
    return Principal(
        actor=meta["actor"],
        tenant=meta["tenant"],
        role=meta["role"],
        scopes=tuple(meta["scopes"]),
        token_id=token_fingerprint(token),
        expires_at=_expiry_epoch(meta.get("expires_at")),
    )


def principal_from_access_token(token) -> Principal | None:
    """从 MCP 官方 AccessToken（Bearer 中间件注入）还原主体。"""
    if token is None:
        return None
    claims = getattr(token, "claims", None) or {}
    return Principal(
        actor=str(getattr(token, "subject", None) or getattr(token, "client_id", "") or ""),
        tenant=str(claims.get("tenant") or "default"),
        role=str(claims.get("role") or "USER").upper(),
        scopes=tuple(getattr(token, "scopes", None) or ()),
        token_id=token_fingerprint(str(getattr(token, "token", "") or "")),
        expires_at=getattr(token, "expires_at", None),
    )


def build_token_verifier(table: dict[str, dict] | None = None):
    """构造 MCP 官方 TokenVerifier（HTTP 传输的 401 由它驱动）。"""
    from mcp.server.auth.provider import AccessToken

    token_table = load_token_table() if table is None else table

    class _StaticTokenVerifier:
        async def verify_token(self, token: str):
            principal = verify_principal(token, token_table)
            if principal is None:
                return None
            return AccessToken(
                token=token,
                client_id=principal.actor,
                scopes=list(principal.scopes) or ["mcp:call"],
                expires_at=principal.expires_at,
                subject=principal.actor,
                claims={"tenant": principal.tenant, "role": principal.role},
            )

    return _StaticTokenVerifier()


def build_auth_settings():
    """MCP AuthSettings：只启用 Bearer 鉴权，不启用 OIDC 发现 / 动态注册。"""
    from mcp.server.auth.settings import AuthSettings

    return AuthSettings(
        issuer_url=MCP_AUTH_ISSUER,
        resource_server_url=None,
        validate_token_resource=False,
    )


def detect_injection(args: Any) -> str:
    """递归扫描入参里的提示词注入特征，返回命中的特征描述（空串=未命中）。"""
    texts: list[str] = []

    def _walk(value: Any) -> None:
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                _walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                _walk(item)

    _walk(args)
    for text in texts:
        lowered = text.lower()
        for pattern, label in _INJECTION_PATTERNS:
            if re.search(pattern, lowered):
                return label
    return ""


def mask_sensitive(value: Any, fields: list[str] | None = None) -> Any:
    """按字段名脱敏（递归 dict / list），审计落盘前调用。"""
    keys = [f.lower() for f in (MCP_AUTH_SENSITIVE_FIELDS if fields is None else fields)]

    def _mask(text: str) -> str:
        if len(text) <= 4:
            return "****"
        return text[:2] + "*" * min(len(text) - 4, 6) + text[-2:]

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            out = {}
            for key, item in node.items():
                if any(field in str(key).lower() for field in keys) and isinstance(item, str):
                    out[key] = _mask(item)
                else:
                    out[key] = _walk(item)
            return out
        if isinstance(node, list):
            return [_walk(item) for item in node]
        return node

    return _walk(value)


def _record(event: str, principal: Principal | None, tool: str, decision: GuardDecision,
            args: dict, started: float) -> None:
    """写一条鉴权审计（append-only JSONL）。审计失败不影响主流程。"""
    try:
        path = Path(MCP_AUTH_AUDIT_LOG)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "event": event,
            "tool": tool,
            "allowed": bool(decision.allowed),
            "reason": decision.reason,
            "level": decision.level,
            "principal": principal.to_dict() if principal else None,
            "args": mask_sensitive(args),
            "ticket_id": decision.ticket_id,
            "ms": int((time.perf_counter() - started) * 1000),
        }
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 审计失败不阻断调用
        pass


def authorize_tool(
    tool_name: str,
    args: dict,
    principal: Principal | None,
    *,
    require_auth: bool = True,
) -> GuardDecision:
    """一次 MCP 工具调用的完整鉴权：认证 → 注入检测 → 二次确认 → 工具级权限。"""
    started = time.perf_counter()
    a = dict(args or {})

    # ① 身份认证：HTTP 传输必须有有效主体；stdio 走进程内信任
    if require_auth and principal is None:
        decision = GuardDecision(False, "未认证：缺少或无效的 Bearer Token", "auth")
        _record("authn_failed", None, tool_name, decision, a, started)
        return decision

    # ② 提示词注入检测：命中直接拒绝，不把「不可信输入」交给工具
    if MCP_AUTH_INJECTION_GUARD:
        hit = detect_injection(a)
        if hit:
            decision = GuardDecision(False, f"参数命中提示词注入特征（{hit}），已拒绝", "injection")
            _record("injection_blocked", principal, tool_name, decision, a, started)
            return decision

    ctx = GuardContext(
        actor=principal.actor if principal else "local-process",
        role=principal.role if principal else "USER",
        tenant=principal.tenant if principal else "local",
        session_id=str(a.get("_session_id") or ""),
        client_ip=str(a.get("_client_ip") or ""),
    )

    # ③ 二次确认：客户端回传 ticket_id，核验「已批准 + 未过期 + 工具与参数指纹一致」
    ticket_id = str(a.pop("_ticket_id", "") or "")
    if ticket_id:
        ticket = get_ticket(ticket_id)
        if ticket is None or ticket.status != "approved":
            decision = GuardDecision(False, f"审批单 {ticket_id[:8]} 未批准或不存在", "confirm")
            _record("confirmation_failed", principal, tool_name, decision, a, started)
            return decision
        if ticket.tool_name != tool_name or ticket.args_hash != hash_args(a):
            decision = GuardDecision(
                False, "审批单与本次工具/参数不一致（防参数替换）", "confirm"
            )
            _record("confirmation_mismatch", principal, tool_name, decision, a, started)
            return decision
        ctx.confirmed = True

    # ④ 工具级权限：白名单 → 角色 → 作用域 → 二次确认 → 参数范围（复用 guardrails）
    decision = check_tool_call(tool_name, a, ctx)
    _record("decision", principal, tool_name, decision, a, started)
    return decision


def auth_enabled() -> bool:
    return MCP_AUTH_ENABLED
