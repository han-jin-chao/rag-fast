"""SQL Server 版用户画像 / 长期事实存储。

与 UserProfileStore（文件后端）公共接口完全一致（get / add / clear / render /
close）：去重、上限、路径安全、异常降级、渲染等逻辑全部复用基类，子类只替换
存储层，落盘到 [user_profile] 表（建表幂等，参考 sql_store.py）。

表结构：
    id INT IDENTITY 主键 / user_id NVARCHAR(128) / kind NVARCHAR(16)
    content NVARCHAR(MAX) / updated_at DATETIME2 DEFAULT GETDATE()

pool 可与 SQLServerSaver / 归档层共用同一连接池（多线程各自借出独立连接）。
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

from .profile import UserProfileStore

log = logging.getLogger(__name__)


class SqlServerUserProfileStore(UserProfileStore):
    """画像落 SQL Server；只覆盖存储层，其余逻辑继承 UserProfileStore。"""

    def __init__(self, pool) -> None:
        # 不调用 super().__init__：基类会设置文件目录，SQL Server 模式用不到
        self.pool = pool
        self.owns_pool = False  # True 时 close() 负责关闭连接池（自建池场景）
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
                    IF OBJECT_ID('[user_profile]', 'U') IS NULL
                    CREATE TABLE [user_profile] (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        user_id NVARCHAR(128) NOT NULL,
                        kind NVARCHAR(16) NOT NULL,
                        content NVARCHAR(MAX) NOT NULL,
                        updated_at DATETIME2 NOT NULL DEFAULT GETDATE()
                    );
                    """)
            self._setup_done = True

    # ---- 存储层钩子：只替换落盘位置 ----
    def _load(self, user_id: str) -> dict:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT kind, content FROM [user_profile] "
                "WHERE user_id = ? ORDER BY id ASC",
                (user_id,),
            )
            rows = cur.fetchall()
        return {
            "profile": [content for kind, content in rows if kind == "profile"],
            "fact": [content for kind, content in rows if kind == "fact"],
        }

    def _save(self, user_id: str, data: dict) -> None:
        # 去重 / 上限已由基类算好，这里整段重写该用户的条目
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM [user_profile] WHERE user_id = ?", (user_id,)
            )
            for kind in ("profile", "fact"):
                for content in data.get(kind, []):
                    cur.execute(
                        "INSERT INTO [user_profile] (user_id, kind, content) "
                        "VALUES (?, ?, ?)",
                        (user_id, kind, content),
                    )

    def _delete(self, user_id: str) -> None:
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM [user_profile] WHERE user_id = ?", (user_id,)
            )

    def close(self) -> None:
        try:
            if self.owns_pool:
                self.pool.close_all()
        except Exception as exc:  # noqa: BLE001 绝不抛异常
            log.warning("关闭用户画像存储失败: %s", exc)
