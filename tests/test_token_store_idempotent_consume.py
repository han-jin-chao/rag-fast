"""P1 回归：TokenStore.consume 需要幂等键，避免重试 / 重复回调重复累加 used。

根因：consume 每次都 `used += tokens` 并 commit，无幂等键；
上游重试、回调重复投递时同一笔用量被累加多次，配额被提前耗尽。

覆盖：
  · 相同 idempotency_key 重复调用只累加一次；
  · 不同 key / 空 key 保持原行为；
  · 去重集合有界（最旧项被淘汰后可再次累加）；
  · 并发同 key 只累加一次（threading.Barrier 起并发）。
"""

from __future__ import annotations

import sys
import threading
import types

import pytest


def _ensure_langchain_core() -> None:
    """token_meter 包 __init__ 会导入 record（依赖 langchain_core），测试环境未安装，注入最小替身。

    与 tests/test_quota_held_accounting.py 的处理方式一致。
    """
    try:
        import langchain_core.callbacks  # noqa: F401

        return
    except ImportError:
        pass

    langchain_core = types.ModuleType("langchain_core")
    langchain_core.__path__ = []
    callbacks = types.ModuleType("langchain_core.callbacks")
    callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})
    langchain_core.callbacks = callbacks
    sys.modules["langchain_core"] = langchain_core
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_core()

from meter_kb.token_meter.store import TokenStore  # noqa: E402


@pytest.fixture
def store(tmp_path):
    """用 tmp_path 建独立库，避免污染 data/tokens.db。"""
    return TokenStore(str(tmp_path / "tokens.db"))


def _consume(store, key, tokens=100, user_id="u1"):
    return store.consume(
        user_id, tokens, "month", 1_000_000,
        username="tester", enable=False, idempotency_key=key,
    )


def test_same_key_is_idempotent(store):
    """用例 1：同一 key 调两次，第二次不累加。"""
    first = _consume(store, "req-1")
    assert first["used"] == 100

    second = _consume(store, "req-1")
    assert second["used"] == 100
    assert store.get_quota("u1")["used"] == 100


def test_different_keys_accumulate(store):
    """用例 2：不同 key 各自累加。"""
    _consume(store, "req-a")
    _consume(store, "req-b")
    assert store.get_quota("u1")["used"] == 200


def test_empty_key_keeps_legacy_behavior(store):
    """用例 3：空 key 不去重，保持原行为。"""
    _consume(store, "")
    _consume(store, "")
    assert store.get_quota("u1")["used"] == 200


def test_bounded_dedup_set_evicts_oldest(store, monkeypatch):
    """用例 4：去重集合有界，最旧 key 被淘汰后可再次累加。"""
    monkeypatch.setattr(store, "_idem_max", 10, raising=False)

    # 写入 11 个不同 key（上限 10）→ 最旧的 k0 被淘汰
    for i in range(11):
        _consume(store, f"k{i}", tokens=10)
    assert store.get_quota("u1")["used"] == 110

    # k0 已被淘汰，再次调用会重新累加
    _consume(store, "k0", tokens=10)
    assert store.get_quota("u1")["used"] == 120


def test_concurrent_same_key_accumulates_once(store):
    """用例 5：并发同 key 各调一次，最终只累加一次。"""
    barrier = threading.Barrier(2)
    results: list[dict] = []

    def worker():
        barrier.wait()
        results.append(_consume(store, "race-key"))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(results) == 2
    assert store.get_quota("u1")["used"] == 100
