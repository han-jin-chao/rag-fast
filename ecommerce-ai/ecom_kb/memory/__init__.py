"""对话记忆子包（项目B，精简版）。

公共入口：
    MemoryStore                 文件归档 + 轻量摘要
    open_checkpointer_and_memory 按 MEMORY_BACKEND 选择后端
"""

from .runtime import open_checkpointer_and_memory
from .store import MemoryStore

__all__ = ["MemoryStore", "open_checkpointer_and_memory"]
