"""记忆后端工厂（参考 meter_kb.memory.runtime，精简为 SQLite / SQL Server 两后端）。

用法：
    with open_checkpointer_and_memory() as (checkpointer, memory):
        agent = build_agent(index, checkpointer=checkpointer)
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from ..config import MEMORY_BACKEND, MEMORY_DIR


@contextmanager
def open_checkpointer_and_memory():
    if MEMORY_BACKEND == "sqlserver":
        # SQL Server 后端：骨架留接口，依赖 pyodbc + ODBC 驱动，需要时再补实现
        raise RuntimeError(
            "项目B 记忆后端 sqlserver 尚未实现，请用 MEMORY_BACKEND=sqlite（骨架默认）"
        )
    else:
        from langgraph.checkpoint.sqlite import SqliteSaver

        from .store import MemoryStore

        Path(MEMORY_DIR).mkdir(parents=True, exist_ok=True)
        with SqliteSaver.from_conn_string(f"{MEMORY_DIR}/checkpoints.db") as checkpointer:
            yield checkpointer, MemoryStore()


__all__ = ["open_checkpointer_and_memory"]
