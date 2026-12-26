"""记忆后端工厂：按 meter_kb/config.py 的 MEMORY_BACKEND 选择 SQLite 或 SQL Server。

- 默认 sqlite：与原有 CLI / 本地行为完全一致（data/memory/checkpoints.db + 归档 jsonl）
- sqlserver：工作记忆走 SQL Server checkpointer，归档走 chat_archive 表
  （删除会话时两张表一并清空，记忆彻底消失）

用法：
    with open_checkpointer_and_memory() as (checkpointer, memory):
        agent = build_agent(index, checkpointer=checkpointer)
"""

from __future__ import annotations

import logging
from contextlib import contextmanager

from ..config import MEMORY_BACKEND, MEMORY_DIR
from ..resource_serde import ResourceSafeSerde

log = logging.getLogger(__name__)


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


def open_profile_store(pool=None):
    """跨会话画像 / 长期事实存储工厂：按 MEMORY_BACKEND 选文件后端或 SQL Server。

    - sqlite：UserProfileStore（落 {MEMORY_DIR}/profile_{user_id}.json）
    - sqlserver：SqlServerUserProfileStore（落 [user_profile] 表）。pool 为 None
      时自建一个 ConnPool（用 mssql_conn_str()），并标记该存储负责关闭它。
    任何异常返回 None，调用方需容忍 None（画像注入属增强能力，不阻断问答）。
    """
    try:
        if MEMORY_BACKEND == "sqlserver":
            from .conn_pool import ConnPool
            from .mssql import mssql_conn_str
            from .sql_profile import SqlServerUserProfileStore

            if pool is None:
                pool = ConnPool(mssql_conn_str())
                try:
                    store = SqlServerUserProfileStore(pool)
                except Exception:
                    pool.close_all()
                    raise
                store.owns_pool = True
                return store
            return SqlServerUserProfileStore(pool)
        from .profile import UserProfileStore

        return UserProfileStore()
    except Exception as exc:  # noqa: BLE001 画像存储不可用不阻断主流程
        log.warning("打开用户画像存储失败：%s", exc)
        return None
