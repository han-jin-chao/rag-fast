"""基于 SQL Server 的 LangGraph checkpointer：把工作记忆从 SQLite 迁到 SQL Server。

实现对照官方 SqliteSaver（langgraph 1.3.3），仅替换存储层为 pyodbc + T-SQL：
  - checkpoints 表：每条状态快照（含 channel_values 全量序列化）
  - writes 表：节点中间写入（pending_writes，流式/工具调用恢复依赖它）
get_delta_channel_history 不重写，走基类默认实现（沿 parent 链回溯），
功能正确，只是性能不如官方针对具体数据库的优化版本，对本项目规模足够。
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    DeltaChannelHistory,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)

try:
    import pyodbc  # 容器/本地需安装微软 ODBC 驱动
except ImportError:  # pragma: no cover
    pyodbc = None  # type: ignore

_FILTER_KEY_RE = re.compile(r"^[a-zA-Z0-9_.-]+$")


def _metadata_predicates(filter_: dict[str, Any]) -> tuple[list[str], list[Any]]:
    """把 metadata 过滤条件翻成 SQL Server 的 JSON_VALUE 谓词。"""
    preds: list[str] = []
    values: list[Any] = []
    for key, val in filter_.items():
        if not _FILTER_KEY_RE.match(key):
            raise ValueError(f"非法 filter 键：{key}")
        if val is None:
            preds.append(
                f"JSON_VALUE(CAST(metadata AS NVARCHAR(MAX)), '$.{key}') IS NULL"
            )
        else:
            if isinstance(val, bool):
                val = 1 if val else 0
            elif isinstance(val, (dict, list)):
                val = json.dumps(val, separators=(",", ":"))
            preds.append(f"JSON_VALUE(CAST(metadata AS NVARCHAR(MAX)), '$.{key}') = ?")
            values.append(val)
    return preds, values


def _search_where(
    config: RunnableConfig | None,
    filter_: dict[str, Any] | None,
    before: RunnableConfig | None,
) -> tuple[str, list[Any]]:
    wheres: list[str] = []
    params: list[Any] = []
    if config is not None:
        wheres.append("thread_id = ?")
        params.append(str(config["configurable"]["thread_id"]))
        ns = config["configurable"].get("checkpoint_ns")
        if ns is not None:
            wheres.append("checkpoint_ns = ?")
            params.append(ns)
        if cid := get_checkpoint_id(config):
            wheres.append("checkpoint_id = ?")
            params.append(cid)
    if filter_:
        p, v = _metadata_predicates(filter_)
        wheres.extend(p)
        params.extend(v)
    if before is not None:
        wheres.append("checkpoint_id < ?")
        params.append(get_checkpoint_id(before))
    return (" WHERE " + " AND ".join(wheres) if wheres else ""), params


_PENDING_WRITES_SQL = (
    "SELECT task_id, channel, [type], [value], task_path, idx FROM [writes] "
    "WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?"
)


def _load_pending_writes(rows, serde):
    return [
        (task_id, channel, serde.loads_typed((type_, value)))
        for task_id, channel, type_, value, _, _ in sorted(
            rows, key=lambda r: writes_sort_key(r[4], r[0], r[5])
        )
    ]


class SQLServerSaver(BaseCheckpointSaver[str]):
    """SQL Server checkpointer，用法与 SqliteSaver 完全一致：

    with SQLServerSaver.from_conn() as memory:
        agent = build_agent(index, checkpointer=memory)
    """

    def __init__(self, pool, *, serde: SerializerProtocol | None = None) -> None:
        super().__init__(serde=serde)
        # pool：SQL Server 连接池，多线程并发时各自借出独立连接
        self.pool = pool
        self.is_setup = False
        self.lock = threading.Lock()

    @classmethod
    @contextmanager
    def from_conn(cls):
        """自建连接池（CLI / 单进程用法），退出时关闭全部连接。"""
        from .conn_pool import ConnPool
        from .mssql import mssql_conn_str

        pool = ConnPool(mssql_conn_str())
        try:
            yield cls(pool)
        finally:
            pool.close_all()

    def setup(self) -> None:
        if self.is_setup:
            return
        with self.lock:
            if self.is_setup:
                return
            conn = self.pool.acquire()
            try:
                self._create_tables(conn)
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    self.pool._discard(conn)
                    conn = None
                raise
            finally:
                if conn is not None:
                    self.pool.release(conn)
            self.is_setup = True

    def _create_tables(self, conn) -> None:
        cur = conn.cursor()
        try:
            cur.execute("""
                IF OBJECT_ID('[checkpoints]', 'U') IS NULL
                CREATE TABLE [checkpoints] (
                    thread_id NVARCHAR(255) NOT NULL,
                    checkpoint_ns NVARCHAR(255) NOT NULL DEFAULT '',
                    checkpoint_id NVARCHAR(255) NOT NULL,
                    parent_checkpoint_id NVARCHAR(255) NULL,
                    [type] NVARCHAR(50) NULL,
                    [checkpoint] VARBINARY(MAX) NULL,
                    [metadata] VARBINARY(MAX) NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
                );
                IF OBJECT_ID('[writes]', 'U') IS NULL
                CREATE TABLE [writes] (
                    thread_id NVARCHAR(255) NOT NULL,
                    checkpoint_ns NVARCHAR(255) NOT NULL DEFAULT '',
                    checkpoint_id NVARCHAR(255) NOT NULL,
                    task_id NVARCHAR(255) NOT NULL,
                    task_path NVARCHAR(255) NOT NULL DEFAULT '',
                    idx INT NOT NULL,
                    channel NVARCHAR(255) NOT NULL,
                    [type] NVARCHAR(50) NULL,
                    [value] VARBINARY(MAX) NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                );
                """)
            conn.commit()
        finally:
            cur.close()

    @contextmanager
    def _cursor(self, commit: bool = True):
        """借一条连接执行 SQL，用完提交 / 回滚再归还（多线程并发安全）。"""
        conn = self.pool.acquire()
        ok = False
        try:
            self.setup()
            cur = conn.cursor()
            try:
                yield cur
            finally:
                cur.close()
            if commit:
                conn.commit()
            ok = True
        finally:
            if not ok and commit:
                try:
                    conn.rollback()
                except Exception:
                    # 回滚都失败说明连接已不可用，直接丢弃不归还脏连接
                    self.pool._discard(conn)
                    conn = None
            if conn is not None:
                self.pool.release(conn)

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        ns = config["configurable"].get("checkpoint_ns", "")
        with self._cursor(commit=False) as cur:
            if cid := get_checkpoint_id(config):
                cur.execute(
                    "SELECT thread_id, checkpoint_id, parent_checkpoint_id, [type], [checkpoint], [metadata] "
                    "FROM [checkpoints] WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?",
                    (str(config["configurable"]["thread_id"]), ns, cid),
                )
            else:
                cur.execute(
                    "SELECT TOP 1 thread_id, checkpoint_id, parent_checkpoint_id, [type], [checkpoint], [metadata] "
                    "FROM [checkpoints] WHERE thread_id = ? AND checkpoint_ns = ? "
                    "ORDER BY checkpoint_id DESC",
                    (str(config["configurable"]["thread_id"]), ns),
                )
            row = cur.fetchone()
            if not row:
                return None
            thread_id, checkpoint_id, parent_cid, type_, checkpoint, metadata = row
            cfg = (
                config
                if get_checkpoint_id(config)
                else {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": ns,
                        "checkpoint_id": checkpoint_id,
                    }
                }
            )
            cur.execute(
                _PENDING_WRITES_SQL,
                (thread_id, ns, str(cfg["configurable"]["checkpoint_id"])),
            )
            return CheckpointTuple(
                cfg,
                self.serde.loads_typed((type_, checkpoint)),
                cast(CheckpointMetadata, json.loads(metadata) if metadata else {}),
                (
                    {
                        "configurable": {
                            "thread_id": thread_id,
                            "checkpoint_ns": ns,
                            "checkpoint_id": parent_cid,
                        }
                    }
                    if parent_cid
                    else None
                ),
                _load_pending_writes(cur.fetchall(), self.serde),
            )

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        where, params = _search_where(config, filter, before)
        sql = (
            "SELECT thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, [type], [checkpoint], [metadata] "
            "FROM [checkpoints]" + where + " ORDER BY checkpoint_id DESC"
        )
        if limit is not None:
            sql += " OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY"
            params = [*params, limit]
        with self._cursor(commit=False) as cur:
            cur.execute(sql, params)
            for (
                thread_id,
                ns,
                checkpoint_id,
                parent_cid,
                type_,
                checkpoint,
                metadata,
            ) in cur.fetchall():
                cur.execute(_PENDING_WRITES_SQL, (thread_id, ns, checkpoint_id))
                writes = cur.fetchall()
                yield CheckpointTuple(
                    {
                        "configurable": {
                            "thread_id": thread_id,
                            "checkpoint_ns": ns,
                            "checkpoint_id": checkpoint_id,
                        }
                    },
                    self.serde.loads_typed((type_, checkpoint)),
                    cast(CheckpointMetadata, json.loads(metadata) if metadata else {}),
                    (
                        {
                            "configurable": {
                                "thread_id": thread_id,
                                "checkpoint_ns": ns,
                                "checkpoint_id": parent_cid,
                            }
                        }
                        if parent_cid
                        else None
                    ),
                    _load_pending_writes(writes, self.serde),
                )

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread_id = str(config["configurable"]["thread_id"])
        ns = config["configurable"]["checkpoint_ns"]
        type_, blob = self.serde.dumps_typed(checkpoint)
        meta = json.dumps(
            get_checkpoint_metadata(config, metadata), ensure_ascii=False
        ).encode("utf-8", "ignore")
        with self._cursor() as cur:
            cur.execute(
                """
                MERGE [checkpoints] AS t
                USING (SELECT ? AS thread_id, ? AS checkpoint_ns, ? AS checkpoint_id,
                              ? AS parent_checkpoint_id, ? AS [type], ? AS [checkpoint], ? AS [metadata]) AS s
                ON (t.thread_id = s.thread_id AND t.checkpoint_ns = s.checkpoint_ns AND t.checkpoint_id = s.checkpoint_id)
                WHEN MATCHED THEN UPDATE SET parent_checkpoint_id = s.parent_checkpoint_id, [type] = s.[type],
                                              [checkpoint] = s.[checkpoint], [metadata] = s.[metadata]
                WHEN NOT MATCHED THEN INSERT (thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, [type], [checkpoint], [metadata])
                    VALUES (s.thread_id, s.checkpoint_ns, s.checkpoint_id, s.parent_checkpoint_id, s.[type], s.[checkpoint], s.[metadata]);
                """,
                (
                    thread_id,
                    ns,
                    checkpoint["id"],
                    config["configurable"].get("checkpoint_id"),
                    type_,
                    blob,
                    meta,
                ),
            )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        rows = [
            (
                str(config["configurable"]["thread_id"]),
                str(config["configurable"]["checkpoint_ns"]),
                str(config["configurable"]["checkpoint_id"]),
                task_id,
                task_path,
                WRITES_IDX_MAP.get(channel, idx),
                channel,
                *self.serde.dumps_typed(value),
            )
            for idx, (channel, value) in enumerate(writes)
        ]
        if not rows:
            return
        with self._cursor() as cur:
            cur.executemany(
                """
                MERGE [writes] AS t
                USING (SELECT ? AS thread_id, ? AS checkpoint_ns, ? AS checkpoint_id,
                              ? AS task_id, ? AS task_path, ? AS idx, ? AS channel,
                              ? AS [type], ? AS [value]) AS s
                ON (t.thread_id = s.thread_id AND t.checkpoint_ns = s.checkpoint_ns
                    AND t.checkpoint_id = s.checkpoint_id AND t.task_id = s.task_id AND t.idx = s.idx)
                WHEN MATCHED THEN UPDATE SET task_path = s.task_path, channel = s.channel, [type] = s.[type], [value] = s.[value]
                WHEN NOT MATCHED THEN INSERT (thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, [type], [value])
                    VALUES (s.thread_id, s.checkpoint_ns, s.checkpoint_id, s.task_id, s.task_path, s.idx, s.channel, s.[type], s.[value]);
                """,
                rows,
            )

    def delete_thread(self, thread_id: str) -> None:
        with self._cursor() as cur:
            cur.execute("DELETE FROM [writes] WHERE thread_id = ?", (str(thread_id),))
            cur.execute(
                "DELETE FROM [checkpoints] WHERE thread_id = ?", (str(thread_id),)
            )

    def get_next_version(self, current: str | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        return f"{current_v + 1:032}.{random.random():016}"

    # —— 异步适配 ——
    # pyodbc 是同步驱动，LangGraph 的异步执行器（astream / interrupt 挂起-恢复）
    # 只调用 aget_tuple / aput / aput_writes / alist；缺这些方法会抛
    # NotImplementedError，导致 MEMORY_BACKEND=sqlserver 时多 Agent 图无法运行。
    # 统一丢到线程池执行，避免阻塞事件循环。
    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ):
        rows = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for tup in rows:
            yield tup

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)
