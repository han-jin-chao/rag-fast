"""SlidingWindowCounter 达 max_keys 上限时的淘汰语义测试。

背景（P2）：旧实现 `_entry_locked` 在 `len(_windows) >= max_keys` 时直接
`popitem(last=False)` 淘汰最久未访问的 key。被淘汰 key 的窗口计数被丢弃；若该 key
仍在窗口内（正在被限流），下一次请求会看到 used=0，等于绕过限流。

修复语义（只改淘汰分支，正常路径不变）：
  · 达上限时先清理「已过期」的 key（deque 为空，或最早记录超出 window_s）；
  · 仍无空间才按 LRU 淘汰最久未访问的 key，且被淘汰的不会是当前请求的 key；
  · LRU 淘汰次数经 `counter.evicted` 可观测；max_keys 语义不变。
"""

from __future__ import annotations

import time

from meter_kb.quotas.window import SlidingWindowCounter


def test_new_key_gets_fresh_count_and_evicts_one_old_key():
    """max_keys=2：A、B 各有计数后加入 C，A 或 B 被淘汰，C 的计数从 0 开始累加。"""
    counter = SlidingWindowCounter(max_keys=2, default_window_s=60.0)
    counter.try_acquire("a", limit=10)
    counter.try_acquire("b", limit=10)

    result = counter.try_acquire("c", limit=10)

    # C 的计数从 0 开始，未被旧 key 的计数污染
    assert result["used"] == 1
    assert result["allowed"] is True
    # 恰好淘汰一个，另一个仍保留
    assert len(counter._windows) == 2
    assert len({"a", "b"} & set(counter._windows)) == 1
    assert counter.evicted == 1


def test_expired_key_is_dropped_before_active_key():
    """A 已过期、B 仍活跃时，加入 C 优先清理过期的 A，B 的计数保留。"""
    window = 0.4
    counter = SlidingWindowCounter(max_keys=2, default_window_s=60.0)

    # A 先建立计数（记录时间最早 → 之后最先过期）
    counter.try_acquire("a", limit=100, window_s=window)
    time.sleep(0.2)
    # B 后建立计数（记录较新）
    counter.try_acquire("b", limit=100, window_s=window)
    time.sleep(0.03)
    # 再访问 A：窗口内未过期但已超限 → 被拒绝，却把 A 刷成「最近访问」，
    # 于是 B 成为 LRU 最久未访问 key（旧实现会误淘汰仍在计数的 B）
    assert counter.try_acquire("a", limit=1, window_s=window)["allowed"] is False
    time.sleep(0.27)

    # 此时 A 已过期、B 仍活跃；加入 C 应清理 A 而非淘汰 B
    result = counter.try_acquire("c", limit=100, window_s=window)

    assert result["used"] == 1
    assert "a" not in counter._windows  # 过期的 A 被清理
    assert counter.used("b") == 1  # 活跃的 B 计数被保留（旧实现此处为 0）
    assert counter.used("c") == 1
    # 未发生 LRU 淘汰（靠清理过期 key 腾出空间）
    assert counter.evicted == 0


def test_window_count_never_exceeds_max_keys():
    """连续加入远超 max_keys 的 key，窗口数始终不超过 max_keys（内存有界）。"""
    counter = SlidingWindowCounter(max_keys=3, default_window_s=60.0)
    for i in range(50):
        counter.try_acquire(f"k{i}", limit=10)
        assert len(counter._windows) <= 3
    assert len(counter._windows) == 3
    assert counter.evicted == 47


def test_same_key_is_never_evicted_by_itself():
    """同一 key 反复访问：max_keys=1 也不自我淘汰，计数持续累加。"""
    counter = SlidingWindowCounter(max_keys=1, default_window_s=60.0)
    for i in range(10):
        result = counter.try_acquire("solo", limit=100)
        assert result["allowed"] is True
        assert result["used"] == i + 1

    assert counter.evicted == 0
    assert "solo" in counter._windows
    assert counter.used("solo") == 10
