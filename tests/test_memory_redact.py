"""记忆链路脱敏：归档落盘 / 摘要压缩前对手机号、身份证、密钥做掩码。

覆盖：
  · 三类敏感信息各自掩码形态正确、原文不出现
  · 正常文本原样返回
  · redact_enabled() 为 False 时归档写原文（保持旧行为）
  · redact_text 内部异常时退回原文（绝不上抛）
  · 往返：archive_append 写入后 list_archive 读出的不是明文
  · 读取兜底：历史存量明文在 list_archive 出口再脱敏一次

说明：meter_kb.memory.__init__ 会 import store（依赖 langchain_core），本机未安装该依赖时
无法以包方式导入 redact。redact 是纯标准库模块，故在导入失败时按文件路径加载，
保证脱敏单测在没有 langchain 的环境也能真实执行（store 相关用例仍按 importorskip 跳过）。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from meter_kb.config import MEMORY_ENHANCE

PHONE = "13812348000"
ID_CARD = "110101199003071234"
SECRET = "sk-1234567890abcd"
SECRET_MASKED = "sk-****abcd"


def _load_redact_standalone():
    """绕过包 __init__，直接从文件加载纯标准库的 redact 模块。"""
    path = Path(__file__).resolve().parent.parent / "meter_kb" / "memory" / "redact.py"
    spec = importlib.util.spec_from_file_location("meter_kb.memory.redact", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    from meter_kb.memory import redact as redact_mod
except ImportError:  # 本机未装 langchain_core，包 __init__ 拉不起 store
    redact_mod = _load_redact_standalone()

redact_text = redact_mod.redact_text
redact_enabled = redact_mod.redact_enabled


@pytest.fixture
def store(tmp_path):
    """注入临时目录，绝不污染仓库的 data/memory/。"""
    pytest.importorskip("langchain_core.messages")
    from meter_kb.memory.store import MemoryStore

    return MemoryStore(str(tmp_path))


# ---------------- redact_text：纯函数 ----------------
def test_redact_masks_phone(monkeypatch):
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", True)
    out = redact_text(f"我的手机号是{PHONE}，随时联系")
    assert PHONE not in out
    assert "138****8000" in out


def test_redact_masks_id_card():
    out = redact_text(f"身份证号 {ID_CARD} 已核验")
    assert ID_CARD not in out
    assert "110101********1234" in out


def test_redact_masks_secret_assignment():
    out = redact_text(f"配置里 api_key={SECRET} 别泄露")
    assert SECRET not in out
    assert f"api_key={SECRET_MASKED}" in out


def test_redact_keeps_normal_text_untouched():
    text = "今天 10:30 开会，订单号 20261226001，共 3 件货"
    assert redact_text(text) == text


def test_redact_text_returns_original_on_internal_error(monkeypatch):
    def _boom(_text):
        raise RuntimeError("boom")

    monkeypatch.setattr(redact_mod, "_redact", _boom)
    text = f"手机号 {PHONE}"
    assert redact_text(text) == text  # 脱敏炸了也不能影响主流程


def test_redact_text_handles_empty_and_none():
    assert redact_text("") == ""
    assert redact_text(None) is None


def test_redact_enabled_reads_config(monkeypatch):
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", False)
    assert redact_enabled() is False
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", True)
    assert redact_enabled() is True


# ---------------- 归档层接线 ----------------
def test_archive_append_writes_plaintext_when_disabled(store, monkeypatch):
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", False)
    store.archive_append("t1", "human", f"手机号 {PHONE}")
    raw = store._archive_path("t1").read_text(encoding="utf-8")
    assert PHONE in raw
    assert store.list_archive("t1")[0]["content"] == f"手机号 {PHONE}"


def test_archive_round_trip_has_no_plaintext(store, monkeypatch):
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", True)
    store.archive_append("t1", "human", f"手机{PHONE} 身份证{ID_CARD} token={SECRET}")
    content = store.list_archive("t1")[0]["content"]
    for plain in (PHONE, ID_CARD, SECRET):
        assert plain not in content
    assert "138****8000" in content and "110101********1234" in content


def test_list_archive_redacts_legacy_plaintext(store, monkeypatch):
    """历史存量数据（脱敏上线前落的明文）在读取出口再兜底一次。"""
    store._archive_path("t1").write_text(
        '{"role": "human", "content": "旧数据手机号 ' + PHONE + '"}\n', encoding="utf-8"
    )
    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", True)
    assert PHONE not in store.list_archive("t1")[0]["content"]


def test_sql_store_archive_round_trip(monkeypatch):
    """SQL Server 版归档层同样落库前脱敏、读取兜底。"""
    pytest.importorskip("langchain_core.messages")
    from meter_kb.memory.sql_store import SqlServerMemoryStore

    monkeypatch.setitem(MEMORY_ENHANCE, "redact_enabled", True)
    pool = _FakePool()
    sql_store = SqlServerMemoryStore(pool)
    sql_store.archive_append("t1", "human", f"手机{PHONE} api_key={SECRET}")

    assert all(PHONE not in c for _tid, _role, c in pool.rows)
    content = sql_store.list_archive("t1")[0]["content"]
    assert PHONE not in content and SECRET not in content
    assert "138****8000" in content


# ---------------- 假 SQL Server 连接池（只实现被引用的方法） ----------------
class _FakeCursor:
    def __init__(self, pool: "_FakePool") -> None:
        self._pool = pool
        self._result: list[tuple] = []

    def execute(self, sql: str, params=None) -> None:
        upper = sql.upper()
        if upper.lstrip().startswith("INSERT"):
            self._pool.rows.append((params[0], params[1], params[2]))
        elif "SELECT" in upper:
            self._result = [
                (role, content)
                for tid, role, content in self._pool.rows
                if tid == params[0]
            ]

    def fetchall(self) -> list[tuple]:
        return list(self._result)

    def close(self) -> None:
        pass


class _FakeConn:
    def __init__(self, pool: "_FakePool") -> None:
        self._pool = pool

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._pool)

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass


class _FakePool:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def acquire(self) -> _FakeConn:
        return _FakeConn(self)

    def release(self, conn) -> None:
        pass
