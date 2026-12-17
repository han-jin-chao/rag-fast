"""对话记忆子包：三层记忆（归档 store + 工作记忆 checkpointer + 摘要整理）与后端工厂。

公共入口：
    MemoryStore                    文件归档 + 摘要压缩（默认实现）
    open_checkpointer_and_memory   按 MEMORY_BACKEND 选择 SQLite / SQL Server 后端

SQL Server 后端实现：sql_checkpoint / sql_store / conn_pool / mssql。
"""

from .runtime import open_checkpointer_and_memory
from .store import MemoryStore

__all__ = ["MemoryStore", "open_checkpointer_and_memory"]
