"""Token 计量与降本（企业级）。

- record: LangChain 埋点 + 异步入库，一次接入覆盖全部 LLM 调用点
- store : token_usage 明细 / token_quota 配额（SQLite WAL）
- quota : 配额分配、周期校验与扣减
- trim  : RAG 上下文按 token 预算裁剪
- context: 调用上下文透传（谁 / 场景 / 会话）
"""

from .cache import AnswerCache, normalize_question
from .context import CallContext, call_context, current, set_context
from .quota import (
    consume,
    get_or_create,
    list_quotas,
    precheck,
    reset_used,
    set_quota,
)
from .record import (
    UsageCallback,
    configure,
    drain,
    get_store,
    is_enabled,
    record_cache_hit,
    record_manual,
)
from .store import TokenStore
from .trim import count_tokens, should_trim, trim_nodes, trim_text

__all__ = [
    "AnswerCache",
    "CallContext",
    "TokenStore",
    "UsageCallback",
    "call_context",
    "configure",
    "consume",
    "count_tokens",
    "current",
    "drain",
    "get_or_create",
    "get_store",
    "is_enabled",
    "list_quotas",
    "normalize_question",
    "precheck",
    "record_cache_hit",
    "record_manual",
    "reset_used",
    "set_context",
    "set_quota",
    "should_trim",
    "trim_nodes",
    "trim_text",
]
