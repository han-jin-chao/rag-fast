"""对话记忆子包：三层记忆（归档 store + 工作记忆 checkpointer + 摘要整理）与后端工厂。

公共入口：
    MemoryStore                    文件归档 + 摘要压缩（默认实现）
    open_checkpointer_and_memory   按 MEMORY_BACKEND 选择 SQLite / SQL Server 后端
    UserProfileStore               跨会话用户画像 / 长期事实存储（文件后端）
    open_profile_store             按 MEMORY_BACKEND 选择画像存储后端

SQL Server 后端实现：sql_checkpoint / sql_store / sql_profile / conn_pool / mssql。

注意：下面的导出改为「按需加载」（PEP 562 `__getattr__`）。
原因是 store / runtime 依赖 langchain_core 与 checkpointer，若包导入即触发，
会让纯规则子模块（如 `meter_kb.memory.retention`）在没有这些依赖的环境里
也无法单独导入与测试。改为惰性导入后，只有真正用到才加载。
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "MemoryStore",
    "UserProfileStore",
    "open_checkpointer_and_memory",
    "open_profile_store",
]

# 导出名 → (所属模块, 属性名)
_EXPORTS: dict[str, tuple[str, str]] = {
    "MemoryStore": ("meter_kb.memory.store", "MemoryStore"),
    "UserProfileStore": ("meter_kb.memory.profile", "UserProfileStore"),
    "open_checkpointer_and_memory": (
        "meter_kb.memory.runtime",
        "open_checkpointer_and_memory",
    ),
    "open_profile_store": ("meter_kb.memory.runtime", "open_profile_store"),
}


def __getattr__(name: str) -> Any:
    """按需导入，避免包级 import 触发重依赖。"""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + list(_EXPORTS))
