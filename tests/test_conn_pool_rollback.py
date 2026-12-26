"""连接池探活必须回滚遗留事务（回归 P1）。

背景：连接池用 autocommit=False 建连。上一任使用者若遗留未提交事务，
归还后下一个借用者会在脏事务里执行，造成锁等待 / 数据串味。
`ConnPool._alive` 在 SELECT 1 探活后必须 rollback，把连接恢复到干净状态；
rollback 失败视为连接不可用，返回 False 交给池丢弃逻辑。

用假连接记录 execute / rollback / close 调用顺序，绕开 pyodbc 与真实数据库：
`object.__new__(ConnPool)` 跳过 `__init__`，避免依赖 MSSQL 配置与 pyodbc。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

# meter_kb.memory.__init__ 会拉入 langchain_core 等重依赖（本机缺失）。
# 这里用一个带 __path__ 的轻量包替身接管 meter_kb.memory，只加载 conn_pool 本身。
if "meter_kb.memory" not in sys.modules:
    _mem = types.ModuleType("meter_kb.memory")
    _mem.__path__ = [str(Path(__file__).resolve().parent.parent / "meter_kb" / "memory")]
    sys.modules["meter_kb.memory"] = _mem
    setattr(sys.modules["meter_kb"], "memory", _mem)

from meter_kb.memory.conn_pool import ConnPool


class _FakeCursor:
    def __init__(self, conn: "_FakeConn") -> None:
        self._conn = conn

    def execute(self, sql: str) -> None:
        self._conn.calls.append(("execute", sql))

    def fetchone(self):
        self._conn.calls.append(("fetchone",))
        return (1,)

    def close(self) -> None:
        self._conn.calls.append(("cursor.close",))


class _FakeConn:
    def __init__(self, rollback_raises: bool = False) -> None:
        self.calls: list[tuple] = []
        self._rollback_raises = rollback_raises

    def cursor(self) -> _FakeCursor:
        self.calls.append(("cursor",))
        return _FakeCursor(self)

    def rollback(self) -> None:
        self.calls.append(("rollback",))
        if self._rollback_raises:
            raise RuntimeError("rollback failed")

    def close(self) -> None:
        self.calls.append(("close",))


def _bare_pool() -> ConnPool:
    """绕过 __init__，避免依赖 pyodbc / MSSQL 配置。"""
    return object.__new__(ConnPool)


def test_alive_rolls_back_after_probe():
    conn = _FakeConn()
    pool = _bare_pool()

    assert pool._alive(conn) is True

    names = [name for name, *_ in conn.calls]
    assert "rollback" in names, f"探活后未回滚，调用序列={conn.calls}"
    assert names.index("execute") < names.index("rollback"), (
        f"rollback 必须在 execute 之后，调用序列={conn.calls}"
    )
    assert "close" not in names, f"探活不应关闭连接，调用序列={conn.calls}"


def test_alive_returns_false_when_rollback_raises():
    conn = _FakeConn(rollback_raises=True)
    pool = _bare_pool()

    # 不抛异常，返回 False 交给池丢弃
    assert pool._alive(conn) is False
    assert ("rollback",) in conn.calls
