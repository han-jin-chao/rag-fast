"""Redis ZSET + Lua 的分布式滑动窗口：多副本共享同一份计数。

进程内 `SlidingWindowCounter` 只对单进程准确；多副本部署（或 gunicorn 多 worker）时，
每个进程各算一份，等于把限额放大了 N 倍。这里把窗口放进 Redis：

  · 用 ZSET 存窗口内的每次占用（score = 毫秒时间戳，member = 唯一 id）；
  · 「清理过期 → 判断 → 写入」三步放在一条 Lua 脚本里原子执行，
    避免并发下的 check-then-act 竞态（8 线程抢 100 额度时不会超发）；
  · 同一份脚本在所有副本间共享同一个 key，天然做到全局精确计数。

降级：Redis 异常（连接失败 / 超时 / 脚本错误）时不直接失败，退回本地窗口
（`SlidingWindowCounter`），并在返回值里带 `"degraded": True` 供上层告警。
此时计数退化为「每副本各自一份」，限额会被放大，但服务不会被打挂。

纯标准库 + redis-py（惰性 import，缺失时 build_client 返回 None）。
"""

from __future__ import annotations

import time
import uuid

from .window import SlidingWindowCounter

__all__ = [
    "LUA_SLIDING_WINDOW",
    "RedisSlidingWindow",
    "build_client",
    "is_available",
]

# 一条完整的原子脚本：
#   KEYS[1] = 完整 key
#   ARGV[1] = now_ms      当前毫秒时间戳
#   ARGV[2] = window_ms   窗口长度（毫秒）
#   ARGV[3] = limit       上限（<=0 表示不限制）
#   ARGV[4] = weight      本次占用额度
#   ARGV[5] = member      唯一成员（同一毫秒内也不能重复，否则 ZADD 会覆盖）
# 返回 {allowed(1/0), used, window_ms}
LUA_SLIDING_WINDOW = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local weight = tonumber(ARGV[4])
local member = ARGV[5]

-- 1) 清理过期：score <= now - window 的记录已滑出窗口
redis.call('ZREMRANGEBYSCORE', key, 0, now_ms - window_ms)

-- 2) 判断：窗口内已有 used 个额度
local used = redis.call('ZCARD', key)
if limit > 0 and used + weight > limit then
  return {0, used, window_ms}
end

-- 3) 写入：score 用时间戳，member 唯一；key 存活 2 个窗口后自动回收
redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms * 2)
return {1, used + weight, window_ms}
""".strip()


class RedisSlidingWindow:
    """Redis ZSET + Lua 的分布式滑动窗口（多副本共享同一份计数）。"""

    def __init__(
        self,
        client,
        default_window_s: float = 60.0,
        key_prefix: str = "quota:sw:",
    ):
        """初始化。

        :param client: 已连接的 redis 客户端（redis.Redis 或兼容实现）。
        :param default_window_s: 默认窗口长度（秒）。
        :param key_prefix: Redis key 前缀，避免与业务 key 冲突。
        """
        self._client = client
        self.default_window_s = max(0.001, float(default_window_s))
        self.key_prefix = key_prefix or ""
        # Redis 不可用时的本地兜底窗口（每副本一份，仅保证不雪崩）
        self._local = SlidingWindowCounter(default_window_s)
        self._degraded_count = 0

    # ------------------------------------------------------------------ #
    # 内部工具
    # ------------------------------------------------------------------ #
    def _window(self, window_s: float | None) -> float:
        return max(0.001, float(window_s)) if window_s is not None else self.default_window_s

    @staticmethod
    def _normalize_weight(weight: int) -> int:
        try:
            value = int(weight)
        except (TypeError, ValueError):
            return 1
        return value if value > 0 else 1

    def _degrade(self, key: str, weight: int, limit: int, window: float) -> dict:
        """Redis 异常：退回本地窗口，并在结果上标记 degraded。"""
        self._degraded_count += 1
        result = self._local.try_acquire(key, weight, limit, window)
        result["degraded"] = True
        return result

    # ------------------------------------------------------------------ #
    # 公开 API
    # ------------------------------------------------------------------ #
    def ping(self) -> bool:
        """Redis 是否可用（不抛异常，失败返回 False）。"""
        try:
            return bool(self._client.ping())
        except Exception:
            return False

    def try_acquire(
        self,
        key: str,
        weight: int = 1,
        limit: int = 0,
        window_s: float | None = None,
    ) -> dict:
        """尝试占用 weight 个额度（Redis 原子执行）。

        返回结构与 :meth:`SlidingWindowCounter.try_acquire` 完全一致；
        Redis 异常时降级为本地窗口，并额外返回 `"degraded": True`。
        """
        window = self._window(window_s)
        step = self._normalize_weight(weight)
        cap = int(limit)
        window_ms = max(1, int(round(window * 1000)))
        now_ms = int(time.time() * 1000)
        full_key = self.key_prefix + key
        member = f"{now_ms}:{uuid.uuid4().hex}"

        try:
            raw = self._client.eval(
                LUA_SLIDING_WINDOW,
                1,
                full_key,
                now_ms,
                window_ms,
                cap,
                step,
                member,
            )
            allowed = bool(int(raw[0]))
            used = int(raw[1])
            # 优先用 PTTL：窗口内最后一条记录过期后 key 才会消失，
            # 拿不到有效值（-1/-2）时退化为窗口长度估算
            pttl = int(self._client.pttl(full_key))
            reset_ms = pttl if pttl > 0 else window_ms
        except Exception:
            return self._degrade(key, step, cap, window)

        remaining = max(0, cap - used) if cap > 0 else -1
        return {
            "allowed": allowed,
            "used": used,
            "limit": cap,
            "remaining": int(remaining),
            "resetAfterMs": max(0, reset_ms),
            "windowS": float(window),
        }

    def reset(self, key: str | None = None) -> None:
        """清空计数。

        :param key: 为 None 时按前缀删除全部窗口 key；否则只删除该 key。
        """
        try:
            if key is None:
                pattern = self.key_prefix + "*"
                scan = getattr(self._client, "scan_iter", None)
                if scan is not None:
                    for item in list(scan(match=pattern)):
                        self._client.delete(item)
            else:
                self._client.delete(self.key_prefix + key)
        except Exception:
            # 清理失败不应影响调用方；本地兜底窗口仍会被清空
            pass
        self._local.reset(key)


def build_client(url: str, timeout: float = 1.0):
    """按 URL 构造 redis 客户端；redis 包缺失或参数非法时返回 None。

    :param url: 如 `redis://:pwd@127.0.0.1:6379/0`。
    :param timeout: 连接 / 读写的 socket 超时（秒），限流调用不能长时间阻塞。
    """
    try:
        import redis
    except Exception:
        return None
    try:
        return redis.Redis.from_url(
            url,
            socket_timeout=timeout,
            socket_connect_timeout=timeout,
            decode_responses=True,
        )
    except Exception:
        return None


def is_available() -> bool:
    """redis 包是否可导入（不建立连接）。"""
    try:
        import redis  # noqa: F401
    except Exception:
        return False
    return True
