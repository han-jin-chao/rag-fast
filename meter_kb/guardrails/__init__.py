"""Agent 越权防护包：策略表、作用域限制、二次验证与审计（纯标准库）。

导出：
    GuardContext / GuardDecision / check_tool_call / coerce_context / GUARD_POLICIES
    Scope / apply_scope / build_scope_from_principal
    ApprovalTicket / create_ticket / approve_ticket / verify_ticket / hash_args
    record_audit / recent_audit
"""

from .approval import (
    ApprovalTicket,
    approve_ticket,
    create_ticket,
    get_ticket,
    hash_args,
    list_tickets,
    verify_ticket,
)
from .audit import recent_audit, record_audit
from .policy import (
    GUARD_POLICIES,
    ROLE_RANK,
    GuardContext,
    GuardDecision,
    check_tool_call,
    coerce_context,
)
from .scope import Scope, apply_scope, build_scope_from_principal

__all__ = [
    "GuardContext",
    "GuardDecision",
    "check_tool_call",
    "coerce_context",
    "GUARD_POLICIES",
    "ROLE_RANK",
    "Scope",
    "apply_scope",
    "build_scope_from_principal",
    "ApprovalTicket",
    "create_ticket",
    "approve_ticket",
    "get_ticket",
    "list_tickets",
    "verify_ticket",
    "hash_args",
    "record_audit",
    "recent_audit",
]
