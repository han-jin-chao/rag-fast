"""记忆后端工厂：按 meter_kb/config.py 的 MEMORY_BACKEND 选择 SQLite 或 SQL Server。

- 默认 sqlite：与原有 CLI / 本地行为完全一致（data/memory/checkpoints.db + 归档 jsonl）
- sqlserver：工作记忆走 SQL Server checkpointer，归档走 chat_archive 表
  （删除会话时两张表一并清空，记忆彻底消失）

用法：
    with open_checkpointer_and_memory() as (checkpointer, memory):
        agent = build_agent(index, checkpointer=checkpointer)
"""

from __future__ import annotations

from contextlib import contextmanager

from ..config import MEMORY_BACKEND, MEMORY_DIR
from ..resource_serde import ResourceSafeSerde


@contextmanager
def open_checkpointer_and_memory():
    if MEMORY_BACKEND == "sqlserver":
        from .conn_pool import ConnPool
        from .mssql import mssql_conn_str
        from .sql_checkpoint import SQLServerSaver
        from .sql_store import SqlServerMemoryStore
        from .store import MemoryStore  # noqa: F401  让子类可继承

        # 连接池：checkpointer 与归档层共用，支撑多人多会话并发问答
        # （单条 pyodbc 连接被多线程同时使用会直接报错）
        pool = ConnPool(mssql_conn_str())
        try:
            saver = SQLServerSaver(pool)
            saver.serde = ResourceSafeSerde(saver.serde)
            yield saver, SqlServerMemoryStore(pool)
        finally:
            pool.close_all()
    else:
        from langgraph.checkpoint.sqlite import SqliteSaver

        from .store import MemoryStore

        with SqliteSaver.from_conn_string(
            f"{MEMORY_DIR}/checkpoints.db"
        ) as checkpointer:
            checkpointer.serde = ResourceSafeSerde(checkpointer.serde)
            yield checkpointer, MemoryStore()
