"""进程内滑动窗口计数器：精确计数，不在窗口边界放行双倍突发。

背景：`meter_kb.resilience.RateLimiter` 是令牌桶，按固定速率补令牌；它在窗口边界
会同时拥有「上一周期剩余 + 本周期新补」的令牌，从而放行约 2 倍突发。需要精确计数
（如「每分钟最多 1000 token」）时应改用滑动窗口：只统计最近 window 秒内的真实占用。

实现要点：
  · 每个 key 维护一个 `(timestamp, weight)` 的 deque，队首最旧；
  · try_acquire 先剔除过期元素，再判断 `used + weight > limit`，因此窗口滑动时
    只有真正过期（超过 window 秒）的占用才会释放额度；
  · 线程安全：一把 threading.Lock 覆盖所有状态（同步路由 / 线程池都会调用）；
  · 内存有界：max_keys 达上限时先清理已过期 key，仍无空间才按 LRU 近似淘汰
    最久未访问的 key（被淘汰的 key 不会是当前请求的 key，避免丢掉仍在计数的配额）。

纯标准库实现，不依赖任何第三方库。
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque

__all__ = ["SlidingWindowCounter"]

# 单个 key 的记录：deque[(时间戳, 权重)]，时间戳用 time.monotonic() 保证不受系统时钟回拨影响
_Entry = deque


class SlidingWindowCounter:
    """进程内滑动窗口计数器（精确计数，不放过边界突发）。"""

    def __init__(self, default_window_s: float = 60.0, max_keys: int = 100000):
        """初始化计数器。

        :param default_window_s: 默认窗口长度（秒）；try_acquire 可用 window_s 覆盖。
        :param max_keys: 最多保留多少个 key，超出时按 LRU 近似淘汰最久未访问的。
        """
        self.default_window_s = max(0.001, float(default_window_s))
        self.max_keys = max(1, int(max_keys))
        # key -> deque[(timestamp, weight)]；OrderedDict 末尾为最近访问，队首为最久未访问
        self._windows: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._rejected = 0
        # max_keys 达上限时因 LRU 被淘汰的 key 次数（清理过期 key 不计入，供观测）
        self._evicted = 0

    # ------------------------------------------------------------------ #
    # 内部工具（调用方需自行持锁）
    # ------------------------------------------------------------------ #
    def _window(self, window_s: float | None) -> float:
        """解析实际窗口长度（秒），至少 1ms。"""
        return max(0.001, float(window_s)) if window_s is not None else self.default_window_s

    @staticmethod
    def _prune(entry: _Entry, now: float, window_s: float) -> None:
        """从队首剔出所有已过期（时间戳 <= now - window_s）的记录。"""
        cutoff = now - window_s
        while entry and entry[0][0] <= cutoff:
            entry.popleft()

    @staticmethod
    def _used_of(entry: _Entry) -> int:
        """窗口内已占用额度之和。"""
        return sum(weight for _, weight in entry)

    @staticmethod
    def _reset_ms(entry: _Entry, now: float, window_s: float) -> int:
        """队首记录过期所需的毫秒数（无记录时 0），用于 429 的 Retry-After。"""
        if not entry:
            return 0
        delta = entry[0][0] + window_s - now
        if delta <= 0:
            return 0
        return math.ceil(delta * 1000.0)

    @staticmethod
    def _normalize_weight(weight: int) -> int:
        """weight <= 0 按 1 处理。"""
        try:
            value = int(weight)
        except (TypeError, ValueError):
            return 1
        return value if value > 0 else 1

    def _drop_expired_locked(self, now: float, window_s: float) -> int:
        """清理所有已过期 key（deque 为空，或最早记录 <= now - window_s）；返回清理数量。

        调用方需持锁。`key` 尚未写入，因此不会误删当前请求的 key。
        """
        cutoff = now - window_s
        stale = [k for k, entry in self._windows.items() if not entry or entry[0][0] <= cutoff]
        for k in stale:
            del self._windows[k]
        return len(stale)

    def _entry_locked(self, key: str, now: float, window_s: float) -> _Entry:
        """取（或建）key 对应的 deque，并刷新 LRU 位置。

        达 max_keys 上限时：先清理已过期的 key 腾出空间；仍无空间才按 LRU 淘汰
        最久未访问的 key。此时 key 尚未写入，`popitem(last=False)` 不会命中它。
        """
        entry = self._windows.get(key)
        if entry is None:
            if len(self._windows) >= self.max_keys:
                self._drop_expired_locked(now, window_s)
                # 仍达上限 → 队首 = 最久未访问，popitem(last=False) 弹出它，避免内存无限增长
                while len(self._windows) >= self.max_keys:
                    self._windows.popitem(last=False)
                    self._evicted += 1
            entry = deque()
            self._windows[key] = entry
        else:
            self._windows.move_to_end(key)
        return entry

    @staticmethod
    def _result(
        used: int,
        limit: int,
        window_s: float,
        reset_ms: int,
        allowed: bool,
    ) -> dict:
        """组装统一返回结构（Redis 实现复用同一份语义）。"""
        remaining = max(0, limit - used) if limit > 0 else -1
        return {
            "allowed": allowed,
            "used": int(used),
            "limit": int(limit),
            "remaining": int(remaining),
            "resetAfterMs": int(reset_ms),
            "windowS": float(window_s),
        }

    # ------------------------------------------------------------------ #
    # 公开 API
    # ------------------------------------------------------------------ #
    def try_acquire(
        self,
        key: str,
        weight: int = 1,
        limit: int = 0,
        window_s: float | None = None,
    ) -> dict:
        """尝试占用 weight 个额度。

        :param key: 限流 / 配额键（如 `user:42`）。
        :param weight: 本次占用额度，<= 0 按 1 处理（TPM 场景可传 token 数）。
        :param limit: 窗口内上限；<= 0 表示不限制（allowed 恒 True，used 仍累加）。
        :param window_s: 窗口长度（秒），缺省用 default_window_s。
        :return: {"allowed","used","limit","remaining","resetAfterMs","windowS"}
          · remaining：剩余额度，limit <= 0 时为 -1（不限）；
          · resetAfterMs：队首记录过期所需毫秒，无记录时 0，可直接用作 Retry-After。
        """
        window = self._window(window_s)
        step = self._normalize_weight(weight)
        cap = int(limit)
        with self._lock:
            self._hits += 1
            now = time.monotonic()
            entry = self._entry_locked(key, now, window)
            self._prune(entry, now, window)
            used = self._used_of(entry)

            if cap > 0 and used + step > cap:
                self._rejected += 1
                allowed = False
            else:
                entry.append((now, step))
                used += step
                allowed = True

            return self._result(
                used,
                cap,
                window,
                self._reset_ms(entry, now, window),
                allowed,
            )

    def used(self, key: str, window_s: float | None = None) -> int:
        """当前窗口内已占用额度（自动剔除过期记录）；key 不存在返回 0。"""
        window = self._window(window_s)
        with self._lock:
            entry = self._windows.get(key)
            if entry is None:
                return 0
            self._windows.move_to_end(key)
            now = time.monotonic()
            self._prune(entry, now, window)
            return self._used_of(entry)

    def snapshot(self, key: str, window_s: float | None = None) -> dict:
        """查看 key 的窗口快照（不占用额度）。

        :return: {"key","used","windowS","resetAfterMs","records"}
          · records：窗口内记录条数（同一时间戳可能多次写入，故不一定等于 used）。
        """
        window = self._window(window_s)
        with self._lock:
            entry = self._windows.get(key)
            if entry is None:
                return {
                    "key": key,
                    "used": 0,
                    "windowS": window,
                    "resetAfterMs": 0,
                    "records": 0,
                }
            self._windows.move_to_end(key)
            now = time.monotonic()
            self._prune(entry, now, window)
            return {
                "key": key,
                "used": self._used_of(entry),
                "windowS": window,
                "resetAfterMs": self._reset_ms(entry, now, window),
                "records": len(entry),
            }

    def reset(self, key: str | None = None) -> None:
        """清空计数。

        :param key: 为 None 时清空全部 key 并归零统计；否则只清空该 key。
        """
        with self._lock:
            if key is None:
                self._windows.clear()
                self._hits = 0
                self._rejected = 0
                self._evicted = 0
            else:
                self._windows.pop(key, None)

    def stats(self) -> dict:
        """汇总计数。

        :return: {"keys": 当前 key 数, "hits": try_acquire 调用总次数, "rejected": 被拒绝次数}
        """
        with self._lock:
            return {
                "keys": len(self._windows),
                "hits": self._hits,
                "rejected": self._rejected,
            }

    @property
    def evicted(self) -> int:
        """因 max_keys 达上限而被 LRU 淘汰的 key 次数（清理过期 key 不计入）。"""
        with self._lock:
            return self._evicted
