"""策略表 + 决策引擎：工具风险分级、角色/部门、作用域、二次确认与参数范围校验。

纯标准库。与 tools 的耦合仅在函数内 import（复用参数规则，避免循环依赖）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .scope import Scope, apply_scope, build_scope_from_principal

# 角色权重：数值越大权限越高
ROLE_RANK = {"USER": 0, "REVIEWER": 1, "ADMIN": 2}
# 具备审批/二次确认资格的角色
APPROVER_ROLES = ("ADMIN", "REVIEWER")

# 工具风险等级（level）：
#   read      —— 只读检索，USER 可用
#   write     —— 计算/组帧类，USER 可用但受作用域约束
#   dangerous —— 外发/写入类，需二次确认，仅 ADMIN/REVIEWER
# min_role 为该工具允许的最低角色。
GUARD_POLICIES: dict[str, dict] = {
    # --- read：USER 可用 ---
    "search_meter_kb": {"level": "read", "min_role": "USER"},
    "list_related_files": {"level": "read", "min_role": "USER"},
    "search_fault_cases": {"level": "read", "min_role": "USER"},
    "compare_documents": {"level": "read", "min_role": "USER"},
    "recommend_meter_model": {"level": "read", "min_role": "USER"},
    "parse_protocol_frame": {"level": "read", "min_role": "USER"},
    "check_protocol_frame": {"level": "read", "min_role": "USER"},
    "list_skills": {"level": "read", "min_role": "USER"},
    "load_skill": {"level": "read", "min_role": "USER"},
    # --- write / 计算：USER 可用但受作用域限制 ---
    "calc_meter_error": {"level": "write", "min_role": "USER"},
    "build_protocol_frame": {"level": "write", "min_role": "USER"},
    # --- dangerous：需二次确认，仅 ADMIN/REVIEWER ---
    "web_search": {
        "level": "dangerous",
        "min_role": "REVIEWER",
        "requires_confirmation": True,
    },
    # 审计日志含调用方 / 参数指纹，属敏感数据导出：只读但需 REVIEWER+ 且二次确认
    "export_audit_log": {
        "level": "dangerous",
        "min_role": "REVIEWER",
        "requires_confirmation": True,
    },
}


@dataclass
class GuardContext:
    """一次工具调用的调用方上下文。"""

    actor: str = "system"
    role: str = "USER"
    department: str = ""
    tenant: str = ""
    is_admin: bool = False
    session_id: str = ""
    client_ip: str = ""
    confirmed: bool = False
    scope: Scope | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class GuardDecision:
    """guardrails 决策结果。"""

    allowed: bool
    reason: str = ""
    level: str = ""
    requires_confirmation: bool = False
    ticket_id: str | None = None
    scope_applied: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "level": self.level,
            "requires_confirmation": self.requires_confirmation,
            "ticket_id": self.ticket_id,
            "scope_applied": self.scope_applied,
        }


def coerce_context(obj) -> GuardContext:
    """把 dict / GuardContext 统一成 GuardContext（validate_action 的 _guard 可能是任意一种）。"""
    if isinstance(obj, GuardContext):
        return obj
    if isinstance(obj, dict):
        scope = obj.get("scope")
        return GuardContext(
            actor=str(obj.get("actor") or "system"),
            role=str(obj.get("role") or "USER").upper(),
            department=str(obj.get("department") or ""),
            tenant=str(obj.get("tenant") or ""),
            is_admin=bool(obj.get("is_admin")),
            session_id=str(obj.get("session_id") or ""),
            client_ip=str(obj.get("client_ip") or ""),
            confirmed=bool(obj.get("confirmed")),
            scope=scope if isinstance(scope, Scope) else None,
            extra=dict(obj.get("extra") or {}),
        )
    return GuardContext()


def _role_ok(role: str, min_role: str) -> bool:
    return ROLE_RANK.get((role or "USER").upper(), 0) >= ROLE_RANK.get(
        min_role or "USER", 0
    )


def check_tool_call(tool_name: str, args: dict, ctx) -> GuardDecision:
    """按 ①白名单 ②角色/部门 ③作用域 ④二次确认 ⑤参数范围 依次校验。"""
    started = time.perf_counter()
    ctx = coerce_context(ctx)
    a = dict(args or {})

    def _finish(decision: GuardDecision) -> GuardDecision:
        try:
            from .audit import record_audit

            record_audit(
                tool_name,
                ctx,
                decision,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception:  # noqa: BLE001 审计失败不阻断
            pass
        return decision

    # ① 工具在白名单（策略表）
    policy = GUARD_POLICIES.get(tool_name)
    if policy is None:
        return _finish(
            GuardDecision(False, f"工具 {tool_name} 不在策略白名单", "", False)
        )

    level = policy["level"]
    min_role = policy.get("min_role", "USER")
    role = str(ctx.role or "USER").upper()
    is_admin = bool(ctx.is_admin) or role == "ADMIN"

    # ② 角色 / 部门权限
    if not is_admin:
        if not _role_ok(role, min_role):
            return _finish(
                GuardDecision(
                    False,
                    f"当前角色 {role} 无权使用工具 {tool_name}（需 {min_role} 及以上）",
                    level,
                )
            )
        depts = policy.get("departments") or []
        if depts and ctx.department not in depts:
            return _finish(
                GuardDecision(False, f"当前部门无权使用工具 {tool_name}", level)
            )

    # ③ 作用域限制
    scope = ctx.scope if ctx.scope is not None else build_scope_from_principal(ctx)
    ok, reason, scoped_args = apply_scope(tool_name, a, scope)
    injected = {k: v for k, v in scoped_args.items() if k not in a}
    if not ok:
        return _finish(
            GuardDecision(False, reason, level, scope_applied=injected)
        )

    # ④ 危险操作二次确认
    requires_confirmation = bool(policy.get("requires_confirmation")) or level == "dangerous"
    if requires_confirmation and not ctx.confirmed:
        ticket_id = None
        try:
            from .approval import create_ticket

            ticket = create_ticket(
                tool_name,
                a,
                ctx,
                reason=f"{tool_name} 属高风险操作，需二次确认后执行",
            )
            ticket_id = ticket.ticket_id
        except Exception:  # noqa: BLE001 建单失败也要返回需要确认
            ticket_id = None
        return _finish(
            GuardDecision(
                False,
                f"工具 {tool_name} 属高风险操作，需要二次确认",
                level,
                requires_confirmation=True,
                ticket_id=ticket_id,
                scope_applied=injected,
            )
        )

    # ⑤ 参数范围：复用 tools 的参数规则（函数内 import 避免循环依赖）
    try:
        from ..tools import _check_params

        ok, reason = _check_params(tool_name, scoped_args)
        if not ok:
            return _finish(
                GuardDecision(False, reason, level, scope_applied=injected)
            )
    except Exception:  # noqa: BLE001 参数校验器不可用时放行，不阻断
        pass

    return _finish(
        GuardDecision(True, "", level, False, None, injected)
    )
