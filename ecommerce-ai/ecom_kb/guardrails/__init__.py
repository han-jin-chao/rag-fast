"""Agent 越权防护包（项目B 工业品 AI 销售）：策略表、作用域、二次确认与审计。

纯标准库实现，不依赖第三方包；工具侧只需在函数体开头调用一次
``check_tool_call``，被拒时把 ``reason`` 回给模型即可（不抛异常）。

导出：
    check_tool_call / GUARD_POLICIES / ROLE_RANK / check_param_ranges
    guardrails_enabled / require_confirm / set_guard_identity
    current_actor / current_role / current_department
    build_scope / apply_scope / ScopeError
    create_ticket / consume_ticket / hash_args
    record / recent / mask_args / mask_text
"""

from .approval import consume_ticket, create_ticket, hash_args
from .audit import mask_args, mask_text, recent, record
from .policy import (
    GUARD_POLICIES,
    ROLE_RANK,
    check_param_ranges,
    check_tool_call,
    current_actor,
    current_department,
    current_role,
    guardrails_enabled,
    require_confirm,
    set_guard_identity,
)
from .scope import ScopeError, apply_scope, build_scope

__all__ = [
    "check_tool_call",
    "check_param_ranges",
    "GUARD_POLICIES",
    "ROLE_RANK",
    "guardrails_enabled",
    "require_confirm",
    "set_guard_identity",
    "current_actor",
    "current_role",
    "current_department",
    "build_scope",
    "apply_scope",
    "ScopeError",
    "create_ticket",
    "consume_ticket",
    "hash_args",
    "record",
    "recent",
    "mask_args",
    "mask_text",
]
