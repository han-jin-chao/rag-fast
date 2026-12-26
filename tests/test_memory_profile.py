"""跨会话用户画像 / 长期事实存储单测（文件后端为主，SQL Server 分支用假连接池打桩）。

覆盖：add→get 往返、去重、上限丢最旧、render 格式与截断、非法 user_id 拒绝、
profile_enabled=False 降级、内部异常降级、clear、SQL Server 后端往返。

只测存储层，不涉及问答注入。用 tmp_path 注入 base_dir，不污染 data/memory/。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

# meter_kb.memory.__init__ 会拉入 langchain_core 等重依赖（本机缺失）。
# 这里用一个带 __path__ 的轻量包替身接管 meter_kb.memory，只加载 profile / sql_profile
# / runtime 本身（与 tests/test_conn_pool_rollback.py 同一手法）。
if "meter_kb.memory" not in sys.modules:
    _mem = types.ModuleType("meter_kb.memory")
    _mem.__path__ = [
        str(Path(__file__).resolve().parent.parent / "meter_kb" / "memory")
    ]
    sys.modules["meter_kb.memory"] = _mem
    setattr(sys.modules["meter_kb"], "memory", _mem)

from meter_kb.memory import profile as profile_mod  # noqa: E402
from meter_kb.memory.profile import UserProfileStore  # noqa: E402
from meter_kb.memory.sql_profile import SqlServerUserProfileStore  # noqa: E402


def _cfg(**overrides):
    """构造一份完整的 MEMORY_ENHANCE 替身（避免依赖真实环境变量）。"""
    base = {
        "redact_enabled": True,
        "profile_enabled": True,
        "profile_max_items": 40,
        "profile_inject_chars": 1200,
        "profile_extract_min_turns": 4,
    }
    base.update(overrides)
    return base


@pytest.fixture
def store(tmp_path):
    return UserProfileStore(tmp_path)


# ---------------- 文件后端 ----------------
def test_add_get_roundtrip(store):
    assert store.add("u1", "profile", "偏好 A") is True
    assert store.add("u1", "fact", "事实 C") is True
    assert store.get("u1") == {"profile": ["偏好 A"], "fact": ["事实 C"]}


def test_add_dedup_ignores_case_and_whitespace(store):
    assert store.add("u1", "profile", "Prefer Dark") is True
    # 大小写 / 首尾空白不同 → 视为重复，不添加
    assert store.add("u1", "profile", "  prefer dark  ") is False
    assert store.get("u1")["profile"] == ["Prefer Dark"]


def test_add_caps_and_drops_oldest(store, monkeypatch):
    monkeypatch.setattr(
        profile_mod, "MEMORY_ENHANCE", _cfg(profile_max_items=3)
    )
    for i in range(5):
        store.add("u1", "profile", f"p{i}")
    # 上限 3：丢最旧，留最新
    assert store.get("u1")["profile"] == ["p2", "p3", "p4"]


def test_render_format(store):
    store.add("u1", "profile", "偏好 A")
    store.add("u1", "profile", "偏好 B")
    store.add("u1", "fact", "事实 C")
    assert (
        store.render("u1")
        == "【长期画像】\n- 偏好 A\n- 偏好 B\n【长期事实】\n- 事实 C"
    )


def test_render_empty_returns_blank(store):
    assert store.render("nobody") == ""


def test_render_truncates_and_keeps_newest(store):
    for i in range(6):
        store.add("u1", "fact", f"事实{i}")
    max_chars = 30
    text = store.render("u1", max_chars=max_chars)
    assert len(text) <= max_chars
    assert "事实5" in text  # 较新的条目优先保留
    assert "事实0" not in text  # 最旧的被丢弃


def test_render_blank_when_disabled_even_with_data(store, monkeypatch):
    store.add("u1", "profile", "偏好 A")
    assert store.render("u1")  # 启用时有内容
    monkeypatch.setattr(
        profile_mod, "MEMORY_ENHANCE", _cfg(profile_enabled=False)
    )
    assert store.render("u1") == ""  # 关闭后不读


@pytest.mark.parametrize("bad", ["", "..", "a/b", "a\\b", "../etc", "x/../../y"])
def test_unsafe_user_id_rejected(store, bad):
    assert store.add(bad, "profile", "x") is False
    assert store.get(bad) == {"profile": [], "fact": []}
    assert store.render(bad) == ""
    store.clear(bad)  # 静默，不抛异常


def test_profile_disabled_add_returns_false(store, monkeypatch):
    monkeypatch.setattr(
        profile_mod, "MEMORY_ENHANCE", _cfg(profile_enabled=False)
    )
    assert store.add("u1", "profile", "x") is False
    assert store.get("u1") == {"profile": [], "fact": []}  # 确实没写


def test_exception_degrades(store, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(store, "_load", _boom)
    monkeypatch.setattr(store, "_save", _boom)
    monkeypatch.setattr(store, "_delete", _boom)
    assert store.get("u1") == {"profile": [], "fact": []}
    assert store.add("u1", "profile", "x") is False
    assert store.render("u1") == ""
    store.clear("u1")  # 不抛异常


def test_clear(store):
    store.add("u1", "profile", "偏好 A")
    store.add("u1", "fact", "事实 C")
    store.clear("u1")
    assert store.get("u1") == {"profile": [], "fact": []}


# ---------------- SQL Server 后端（假连接池打桩）----------------
class _FakeCursor:
    def __init__(self, db):
        self._db = db
        self._rows = []

    def execute(self, sql, params=()):
        stmt = sql.strip().upper()
        if "CREATE TABLE" in stmt:
            return
        if stmt.startswith("DELETE"):
            self._db.pop(params[0], None)
        elif stmt.startswith("SELECT"):
            self._rows = list(self._db.get(params[0], []))
        elif stmt.startswith("INSERT"):
            user_id, kind, content = params
            self._db.setdefault(user_id, []).append((kind, content))
        else:  # pragma: no cover
            raise AssertionError(f"未预期的 SQL: {sql}")

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _FakeConn:
    def __init__(self, db):
        self._db = db

    def cursor(self):
        return _FakeCursor(self._db)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class _FakePool:
    def __init__(self):
        self.db = {}
        self.discarded = []

    def acquire(self):
        return _FakeConn(self.db)

    def release(self, conn):
        pass

    def _discard(self, conn):
        self.discarded.append(conn)

    def close_all(self):
        pass


def test_sql_store_roundtrip_and_cap(monkeypatch):
    monkeypatch.setattr(
        profile_mod, "MEMORY_ENHANCE", _cfg(profile_max_items=3)
    )
    store = SqlServerUserProfileStore(_FakePool())
    assert store.add("u1", "profile", "偏好 A") is True
    assert store.add("u1", "profile", "偏好 A") is False  # 去重
    assert store.add("u1", "fact", "事实 C") is True
    assert store.get("u1") == {"profile": ["偏好 A"], "fact": ["事实 C"]}

    for i in range(5):
        store.add("u1", "fact", f"事实{i}")
    assert store.get("u1")["fact"] == ["事实2", "事实3", "事实4"]

    text = store.render("u1", max_chars=40)
    assert len(text) <= 40 and "事实4" in text

    store.clear("u1")
    assert store.get("u1") == {"profile": [], "fact": []}


# ---------------- 工厂 ----------------
def test_open_profile_store_sqlite(monkeypatch):
    from meter_kb.memory import runtime as runtime_mod

    monkeypatch.setattr(runtime_mod, "MEMORY_BACKEND", "sqlite")
    store = runtime_mod.open_profile_store()
    assert isinstance(store, UserProfileStore)
    store.close()
