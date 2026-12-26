"""SQL Server 版归档层：把对话原文从 jsonl 文件迁到 chat_archive 表。

与 MemoryStore 接口完全一致（archive_append / clear_archive / list_archive），
compact_if_needed / finalize 直接继承自 MemoryStore——它们只操作 agent 状态机，
不依赖文件，子类无需重写。

建表幂等：构造时自动 CREATE TABLE IF NOT EXISTS，跨进程并发启动也安全。
"""

import threading
from contextlib import contextmanager

from .redact import redact_enabled, redact_text
from .store import MemoryStore


class SqlServerMemoryStore(MemoryStore):
    """归档层走 SQL Server，工作记忆由同连接上的 SQLServerSaver 负责。"""

    def __init__(self, pool) -> None:
        # 不调用 super().__init__：基类会创建 data/memory 目录，SQL Server 模式用不到
        # pool：与 SQLServerSaver 共用同一连接池，多线程并发各自借出独立连接
        self.pool = pool
        self._lock = threading.Lock()
        self._setup_done = False
        self._setup()

    @contextmanager
    def _cursor(self, commit: bool = True):
        """借连接执行 SQL，结束提交 / 回滚后归还（并发安全）。"""
        conn = self.pool.acquire()
        ok = False
        try:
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
                    self.pool._discard(conn)
                    conn = None
            if conn is not None:
                self.pool.release(conn)

    # ---- 建表（幂等）----
    def _setup(self) -> None:
        if self._setup_done:
            return
        with self._lock:
            if self._setup_done:
                return
            with self._cursor() as cur:
                cur.execute("""
                    IF OBJECT_ID('[chat_archive]', 'U') IS NULL
                    CREATE TABLE [chat_archive] (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        thread_id NVARCHAR(255) NOT NULL,
                        role NVARCHAR(50) NOT NULL,
                        content NVARCHAR(MAX) NOT NULL,
                        create_time DATETIME NOT NULL DEFAULT GETDATE()
                    );
                    """)
            self._setup_done = True

    # ---- ① 归档：每轮原文 append，永不删（除非删会话）----
    def archive_append(self, thread_id: str, role: str, content: str) -> None:
        if redact_enabled():  # 落库前脱敏：手机号 / 身份证 / 密钥掩码，防 PII 长期留档
            content = redact_text(content)
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO [chat_archive] (thread_id, role, content) VALUES (?, ?, ?)",
                (str(thread_id), role, content),
            )

    def clear_archive(self, thread_id: str) -> None:
        """删除指定会话的全部归档原文，不影响其他会话。"""
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM [chat_archive] WHERE thread_id = ?", (str(thread_id),)
            )

    def list_archive(self, thread_id: str) -> list[dict]:
        """读取某会话的归档消息（role / content），按写入顺序返回。"""
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT role, content FROM [chat_archive] "
                "WHERE thread_id = ? ORDER BY id ASC",
                (str(thread_id),),
            )
            rows = [
                {"role": role, "content": content} for role, content in cur.fetchall()
            ]
        if redact_enabled():  # 读取兜底：历史存量数据可能仍有明文，返回前再脱敏一次
            for row in rows:
                row["content"] = redact_text(row["content"])
        return rows
