"""配额与限流：滑动窗口计数（进程内 / Redis 分布式）与预扣账本。

  · window.SlidingWindowCounter：进程内滑动窗口，精确计数，不在窗口边界放行突发；
  · redis_window.RedisSlidingWindow：Redis ZSET + Lua 的分布式窗口，多副本共享计数；
  · ledger.ReservationLedger：配额预扣 → 结算 / 退还（总量与成本维度）。

限流（瞬时速率，令牌桶见 meter_kb.resilience）与配额（周期总量）是两件事，
这里补齐的是「需要精确计数」的那一半。
"""

from .redis_window import (
    LUA_SLIDING_WINDOW,
    RedisSlidingWindow,
    build_client,
    is_available,
)
from .window import SlidingWindowCounter

__all__ = [
    "LUA_SLIDING_WINDOW",
    "RedisSlidingWindow",
    "ReservationLedger",
    "SlidingWindowCounter",
    "build_client",
    "is_available",
]


def __getattr__(name: str):
    """惰性导出 ReservationLedger，避免账本模块的问题影响窗口计数器导入。"""
    if name == "ReservationLedger":
        from .ledger import ReservationLedger

        return ReservationLedger
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
