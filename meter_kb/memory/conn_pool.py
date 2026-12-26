"""SQL Server 连接池：支撑多人多会话并发问答。

背景：FastAPI 把同步流式生成器丢进线程池执行，多个用户 / 多个会话会并发访问
checkpointer 与归档层。pyodbc 连接不是线程安全的，单条连接被多线程同时使用会
直接抛错，表现为前端 "network error" / "AI 服务调用失败"。
这里用一个小连接池把"借出 → 使用 → 归还"串起来：

- 借出时 SELECT 1 探活，失效连接丢弃重建（SQL Server 重启后能自愈）
- 归还前由调用方提交 / 回滚，避免脏事务被下一个使用者继承
- 池大小与借连接超时在 meter_kb/config.py 的 MSSQL 段配置
"""

from __future__ import annotations

import queue
import threading

from ..config import MSSQL

try:
    import pyodbc
except ImportError:  # pragma: no cover
    pyodbc = None  # type: ignore


class ConnPool:
    """线程安全的 pyodbc 连接池（LIFO 复用热连接）。"""

    def __init__(
        self,
        conn_str: str,
        size: int | None = None,
        borrow_timeout: float | None = None,
    ) -> None:
        self._conn_str = conn_str
        self._size = size or MSSQL["pool_size"]
        self._borrow_timeout = borrow_timeout or MSSQL["pool_timeout"]
        self._pool: queue.LifoQueue = queue.LifoQueue()
        self._created = 0
        self._lock = threading.Lock()

    def _connect(self):
        return pyodbc.connect(self._conn_str, autocommit=False)

    @staticmethod
    def _alive(conn) -> bool:
        """探活：连接已被 SQL Server 断开时返回 False。

        探活后回滚，清掉上一任使用者可能遗留的未提交事务，避免脏事务随连接
        归还被下一个借用者继承（锁等待 / 数据串味）。rollback 失败视为连接
        不可用，返回 False 交给池丢弃逻辑。
        """
        try:
            cur = conn.cursor()
            try:
                cur.execute("SELECT 1")
                cur.fetchone()
            finally:
                cur.close()
            conn.rollback()
            return True
        except Exception:
            return False

    def acquire(self):
        """借一条可用连接；池空且有余额时新建，否则等待归还。"""
        while True:
            try:
                conn = self._pool.get_nowait()
            except queue.Empty:
                with self._lock:
                    if self._created < self._size:
                        self._created += 1
                        try:
                            return self._connect()
                        except Exception:
                            self._created -= 1
                            raise
                try:
                    conn = self._pool.get(timeout=self._borrow_timeout)
                except queue.Empty:
                    raise RuntimeError(
                        f"SQL Server 连接池耗尽（size={self._size}），"
                        "可调大 MSSQL_POOL_SIZE"
                    )
            if self._alive(conn):
                return conn
            # 失效连接：关掉并占用一个额度重建
            self._discard(conn)

    def _discard(self, conn) -> None:
        try:
            conn.close()
        except Exception:
            pass
        with self._lock:
            self._created -= 1

    def release(self, conn) -> None:
        """归还连接，供下一个使用者复用。"""
        if conn is None:
            return
        self._pool.put(conn)

    def close_all(self) -> None:
        """进程退出时关闭全部连接。"""
        while True:
            try:
                conn = self._pool.get_nowait()
            except queue.Empty:
                break
            try:
                conn.close()
            except Exception:
                pass
        with self._lock:
            self._created = 0
