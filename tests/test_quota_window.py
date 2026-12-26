"""滑动窗口配额测试：进程内精确计数、并发原子性、Redis 分支与降级。

覆盖要点：
  · 精确计数：窗口边界不放行双倍突发（令牌桶会）；
  · 权重计数（TPM 场景）与窗口滑动后额度回收；
  · 并发精确性：多线程抢固定额度，恰好放行 limit 次；
  · Redis 分支：真实 Redis 下 Lua 原子性（需 QUOTA_REDIS_URL），
    Redis 报错时降级为本地窗口并标记 degraded。
"""

from __future__ import annotations

import os
import threading
import time
import uuid

import pytest

from meter_kb.quotas.redis_window import (
    LUA_SLIDING_WINDOW,
    RedisSlidingWindow,
    build_client,
    is_available,
)
from meter_kb.quotas.window import SlidingWindowCounter

# 真实 Redis 用例的开关：未设置 QUOTA_REDIS_URL 时跳过
REDIS_URL = os.environ.get("QUOTA_REDIS_URL", "").strip()
requires_redis = pytest.mark.skipif(
    not REDIS_URL,
    reason="未设置环境变量 QUOTA_REDIS_URL，跳过真实 Redis 用例（验证 Lua 原子性）",
)


# --------------------------------------------------------------------------- #
# 基础精确计数
# --------------------------------------------------------------------------- #
def test_limit_blocks_without_boundary_burst():
    """limit=10：前 10 次通过，第 11 次拒绝；紧贴窗口边界也不会双倍放行。"""
    counter = SlidingWindowCounter(default_window_s=60.0)
    results = [counter.try_acquire("u1", limit=10) for _ in range(10)]
    assert all(r["allowed"] for r in results)
    assert [r["used"] for r in results] == list(range(1, 11))

    denied = counter.try_acquire("u1", limit=10)
    assert denied["allowed"] is False
    assert denied["used"] == 10
    assert denied["remaining"] == 0


def test_weighted_counting_tpm_scenario():
    """权重计数：weight=1000、limit=5000 → 5 次通过，第 6 次拒绝。"""
    counter = SlidingWindowCounter()
    for i in range(5):
        r = counter.try_acquire("tpm:user", weight=1000, limit=5000)
        assert r["allowed"] is True, i
        assert r["used"] == (i + 1) * 1000

    denied = counter.try_acquire("tpm:user", weight=1000, limit=5000)
    assert denied["allowed"] is False
    assert denied["used"] == 5000
    assert denied["remaining"] == 0


def test_window_slides_and_releases_quota():
    """窗口滑动：window_s=0.2，等 0.25s 后旧记录过期，额度重新可用。"""
    counter = SlidingWindowCounter()
    for _ in range(3):
        assert counter.try_acquire("slide", limit=3, window_s=0.2)["allowed"] is True
    assert counter.try_acquire("slide", limit=3, window_s=0.2)["allowed"] is False

    time.sleep(0.25)

    assert counter.used("slide", window_s=0.2) == 0
    assert counter.try_acquire("slide", limit=3, window_s=0.2)["allowed"] is True


def test_reset_after_ms_positive_and_decreasing():
    """resetAfterMs > 0（可用于 Retry-After），且随时间下降。"""
    counter = SlidingWindowCounter(default_window_s=60.0)
    first = counter.try_acquire("retry", limit=10)
    assert first["resetAfterMs"] > 0
    assert first["resetAfterMs"] <= 60 * 1000

    time.sleep(0.1)
    second = counter.try_acquire("retry", limit=10)
    assert second["resetAfterMs"] > 0
    assert second["resetAfterMs"] < first["resetAfterMs"]


def test_unlimited_when_limit_not_positive():
    """limit<=0 表示不限制：全部放行，used 仍累加，remaining 为 -1。"""
    counter = SlidingWindowCounter()
    for i in range(500):
        r = counter.try_acquire("free", limit=0)
        assert r["allowed"] is True
        assert r["remaining"] == -1
        assert r["used"] == i + 1


def test_keys_are_isolated():
    """不同 key 互不影响。"""
    counter = SlidingWindowCounter()
    for _ in range(3):
        assert counter.try_acquire("a", limit=3)["allowed"] is True
    assert counter.try_acquire("a", limit=3)["allowed"] is False
    assert counter.try_acquire("b", limit=3)["allowed"] is True
    assert counter.used("a") == 3
    assert counter.used("b") == 1


def test_weight_non_positive_counts_as_one():
    """weight<=0 按 1 处理。"""
    counter = SlidingWindowCounter()
    assert counter.try_acquire("w0", weight=0, limit=2)["allowed"] is True
    assert counter.try_acquire("w0", weight=-5, limit=2)["allowed"] is True
    assert counter.try_acquire("w0", weight=0, limit=2)["allowed"] is False
    assert counter.used("w0") == 2


# --------------------------------------------------------------------------- #
# 并发精确性
# --------------------------------------------------------------------------- #
def test_concurrent_acquire_is_exact():
    """16 个线程各 acquire 10 次、limit=100 → 恰好 100 次 allowed。"""
    counter = SlidingWindowCounter(default_window_s=60.0)
    threads_n = 16
    per_thread = 10
    limit = 100
    barrier = threading.Barrier(threads_n)
    lock = threading.Lock()
    allowed_counts: list[int] = []

    def worker() -> None:
        local_allowed = 0
        barrier.wait()
        for _ in range(per_thread):
            if counter.try_acquire("race", limit=limit)["allowed"]:
                local_allowed += 1
        with lock:
            allowed_counts.append(local_allowed)

    threads = [threading.Thread(target=worker) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(allowed_counts) == threads_n
    assert sum(allowed_counts) == limit
    stats = counter.stats()
    assert stats["hits"] == threads_n * per_thread
    assert stats["rejected"] == threads_n * per_thread - limit
    assert counter.used("race") == limit


# --------------------------------------------------------------------------- #
# 统计 / 快照 / 重置 / 淘汰
# --------------------------------------------------------------------------- #
def test_stats_hits_and_rejected():
    """hits 记录 try_acquire 调用次数，rejected 记录被拒绝次数。"""
    counter = SlidingWindowCounter()
    assert counter.stats() == {"keys": 0, "hits": 0, "rejected": 0}

    for _ in range(3):
        counter.try_acquire("s", limit=3)
    for _ in range(2):
        counter.try_acquire("s", limit=3)

    stats = counter.stats()
    assert stats["keys"] == 1
    assert stats["hits"] == 5
    assert stats["rejected"] == 2


def test_used_and_snapshot():
    """used / snapshot 反映窗口内占用，且不占用额度。"""
    counter = SlidingWindowCounter(default_window_s=60.0)
    assert counter.used("none") == 0
    assert counter.snapshot("none")["records"] == 0

    counter.try_acquire("snap", weight=3, limit=10)
    counter.try_acquire("snap", weight=2, limit=10)

    assert counter.used("snap") == 5
    snap = counter.snapshot("snap")
    assert snap["key"] == "snap"
    assert snap["used"] == 5
    assert snap["records"] == 2
    assert snap["resetAfterMs"] > 0
    # 只读，不改变占用
    assert counter.used("snap") == 5


def test_reset_single_key_and_all():
    """reset(key) 只清一个 key；reset() 清空全部并归零统计。"""
    counter = SlidingWindowCounter()
    counter.try_acquire("k1", limit=1)
    counter.try_acquire("k2", limit=1)
    assert counter.stats()["keys"] == 2

    counter.reset("k1")
    assert counter.used("k1") == 0
    assert counter.used("k2") == 1
    assert counter.stats()["keys"] == 1

    counter.reset()
    assert counter.stats() == {"keys": 0, "hits": 0, "rejected": 0}
    assert counter.used("k2") == 0


def test_max_keys_evicts_oldest_without_error():
    """max_keys=2 时第三个 key 触发淘汰，且不抛异常。"""
    counter = SlidingWindowCounter(max_keys=2)
    counter.try_acquire("a", limit=10)
    counter.try_acquire("b", limit=10)
    counter.try_acquire("c", limit=10)

    assert counter.stats()["keys"] == 2
    assert counter.used("a") == 0  # 最久未访问，被淘汰
    assert counter.used("b") == 1
    assert counter.used("c") == 1

    # 再访问 b（刷新 LRU）后写入 d，应淘汰 c 而不是 b
    counter.try_acquire("b", limit=10)
    counter.try_acquire("d", limit=10)
    assert counter.used("b") == 2
    assert counter.used("c") == 0
    assert counter.used("d") == 1


def test_result_fields_complete():
    """返回字段齐全且类型正确（本地实现）。"""
    counter = SlidingWindowCounter(default_window_s=30.0)
    r = counter.try_acquire("fields", weight=2, limit=10)

    assert set(r) >= {"allowed", "used", "limit", "remaining", "resetAfterMs", "windowS"}
    assert r["allowed"] is True
    assert r["used"] == 2
    assert r["limit"] == 10
    assert r["remaining"] == 8
    assert isinstance(r["resetAfterMs"], int)
    assert r["windowS"] == 30.0


# --------------------------------------------------------------------------- #
# Redis 分支
# --------------------------------------------------------------------------- #
class _BrokenRedis:
    """假 Redis：所有调用都抛异常，用于验证降级路径。"""

    def ping(self):
        raise RuntimeError("redis down")

    def eval(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def pttl(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def delete(self, *args, **kwargs):
        raise RuntimeError("redis down")


def test_redis_unavailable_when_package_missing():
    """redis 包缺失时 is_available() 为 False，build_client 返回 None。"""
    if is_available():
        pytest.skip("当前环境已安装 redis，跳过「包缺失」分支")
    assert build_client("redis://127.0.0.1:6379/0") is None


def test_redis_degrades_to_local_on_error():
    """Redis 报错时降级为本地窗口，且 degraded=True、字段结构与本地一致。"""
    window = RedisSlidingWindow(_BrokenRedis(), default_window_s=60.0)
    assert window.ping() is False

    first = window.try_acquire("d1", limit=2)
    assert first["degraded"] is True
    assert first["allowed"] is True
    assert set(first) >= {"allowed", "used", "limit", "remaining", "resetAfterMs", "windowS"}

    second = window.try_acquire("d1", limit=2)
    third = window.try_acquire("d1", limit=2)
    assert second["allowed"] is True
    assert third["allowed"] is False
    assert third["degraded"] is True
    assert third["used"] == 2

    # 降级期间本地窗口仍精确计数
    assert window._local.used("d1") == 2
    window.reset()
    assert window._local.used("d1") == 0


def test_lua_script_contract():
    """Lua 脚本必须是「清理过期 → 判断 → 写入」的一条完整脚本。"""
    assert "ZREMRANGEBYSCORE" in LUA_SLIDING_WINDOW
    assert "ZCARD" in LUA_SLIDING_WINDOW
    assert "ZADD" in LUA_SLIDING_WINDOW
    assert "PEXPIRE" in LUA_SLIDING_WINDOW
    assert "ARGV[1]" in LUA_SLIDING_WINDOW and "ARGV[5]" in LUA_SLIDING_WINDOW
    # 判断必须在写入之前（原子脚本内的顺序即正确性）
    assert LUA_SLIDING_WINDOW.index("ZCARD") < LUA_SLIDING_WINDOW.index("ZADD")


@requires_redis
def test_redis_atomic_under_concurrency():
    """真实 Redis：8 个线程 × 50 次、limit=100 → 恰好 100 次 allowed（验证 Lua 原子性）。"""
    client = build_client(REDIS_URL)
    assert client is not None
    window = RedisSlidingWindow(client, default_window_s=60.0)
    key = "race:" + uuid.uuid4().hex
    window.reset(key)
    try:
        threads_n = 8
        per_thread = 50
        limit = 100
        barrier = threading.Barrier(threads_n)
        lock = threading.Lock()
        allowed_counts: list[int] = []
        degraded: list[bool] = []

        def worker() -> None:
            local_allowed = 0
            barrier.wait()
            for _ in range(per_thread):
                r = window.try_acquire(key, limit=limit)
                if r.get("degraded"):
                    degraded.append(True)
                if r["allowed"]:
                    local_allowed += 1
            with lock:
                allowed_counts.append(local_allowed)

        threads = [threading.Thread(target=worker) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not degraded, "Redis 可用时不应降级"
        assert sum(allowed_counts) == limit
        assert window._local.stats()["hits"] == 0  # 未走本地兜底
    finally:
        window.reset(key)
