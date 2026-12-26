"""可靠性基础设施：重试（指数退避 + 抖动）、熔断器、令牌桶限流。

纯标准库实现，无第三方依赖；供 LLM / 检索等外部调用复用。

设计要点：
  · retry：只重试「可重试」异常（网络 / 超时 / HTTP 5xx / 429），
    非重试异常立即抛出，避免把参数错误等业务异常也重试。
  · CircuitBreaker：连续失败达阈值后打开，恢复期内快速失败，
    超时后半开试探；由调用方在成功 / 失败时回调 record_*。
  · RateLimiter：令牌桶，无可用令牌时抛 RateLimitExceeded（HTTP 429）。
"""

from __future__ import annotations

import asyncio
import random
import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")

__all__ = [
    "CircuitBreaker",
    "CircuitBreakerOpen",
    "RateLimitExceeded",
    "RateLimiter",
    "async_retry",
    "is_retryable",
    "retry",
]


# ============================ 可重试异常判定 ============================
# 按异常类名匹配网络 / 超时类异常，避免依赖具体第三方库（requests / httpx / openai 通用）。
_RETRYABLE_EXC_TOKENS = (
    "Timeout",
    "Connect",
    "Connection",
    "APIConnection",
    "ServiceUnavailable",
    "RemoteProtocol",
    "Protocol",
    "BrokenPipe",
    "ChunkedEncoding",
    "NewConnection",
    "MaxRetry",
    "SSLError",
    "Gateway",
    "BadGateway",
)


def _status_code(exc: BaseException) -> int | None:
    """尽力从异常对象中提取 HTTP 状态码（requests / httpx / openai 通用）。"""
    for attr in ("status_code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    if response is not None:
        value = getattr(response, "status_code", None)
        if isinstance(value, int):
            return value
    return None


def is_retryable(exc: BaseException) -> bool:
    """判断异常是否可重试：网络 / 超时类，或 HTTP 5xx / 429。"""
    code = _status_code(exc)
    if code is not None:
        return code >= 500 or code == 429
    if any(token in type(exc).__name__ for token in _RETRYABLE_EXC_TOKENS):
        return True
    return isinstance(exc, (ConnectionError, TimeoutError))


def _backoff(attempt: int, base_delay: float, max_delay: float) -> float:
    """指数退避 + 全抖动：第 attempt 次失败后等待 0 ~ min(max_delay, base*2^(attempt-1)) 秒。"""
    ceiling = min(max_delay, base_delay * (2 ** (attempt - 1)))
    return random.uniform(0.0, max(0.0, ceiling))


# ============================ 重试 ============================
def retry(
    callable: Callable[[], T],
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 5.0,
    retry_on: type[BaseException] | tuple[type[BaseException], ...] = Exception,
) -> T:
    """带指数退避 + 抖动的重试。

    :param callable: 无参可调用对象（用 lambda 包裹需要传参的调用）。
    :param max_attempts: 总尝试次数（含首次），至少 1。
    :param base_delay: 退避基数（秒）。
    :param max_delay: 单次退避上限（秒）。
    :param retry_on: 需要纳入重试判定的异常类型；其余异常直接抛出。
    :raises: 最后一次捕获的异常（不可重试或次数用尽时）。
    """
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            return callable()
        except retry_on as exc:
            if attempt >= attempts or not is_retryable(exc):
                raise
            time.sleep(_backoff(attempt, base_delay, max_delay))
    # 理论上不可达（循环内必返回或抛出）
    raise RuntimeError("retry: unreachable")


async def async_retry(
    callable: Callable[[], Any],
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 5.0,
    retry_on: type[BaseException] | tuple[type[BaseException], ...] = Exception,
) -> Any:
    """async 版 retry：语义与 :func:`retry` 一致，用于 await 调用。"""
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            return await callable()
        except retry_on as exc:
            if attempt >= attempts or not is_retryable(exc):
                raise
            await asyncio.sleep(_backoff(attempt, base_delay, max_delay))
    raise RuntimeError("async_retry: unreachable")


# ============================ 熔断器 ============================
class CircuitBreakerOpen(RuntimeError):
    """熔断器打开时抛出的异常（快速失败，不发起真实调用）。"""


class CircuitBreaker:
    """熔断器：连续失败达阈值 → 打开；恢复期后转半开试探；成功则关闭。

    用法::

        breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=30)
        result = breaker.call(lambda: do_something())
    """

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 30.0):
        self.failure_threshold = max(1, int(failure_threshold))
        self.recovery_timeout = max(0.0, float(recovery_timeout))
        self._failures = 0
        self._state = self.CLOSED
        self._opened_at = 0.0
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def failures(self) -> int:
        with self._lock:
            return self._failures

    def allow(self) -> bool:
        """当前是否允许发起调用；打开且未到恢复时间返回 False。

        打开状态超过 recovery_timeout 后自动转半开并放行一次试探。
        """
        with self._lock:
            if self._state == self.OPEN:
                if time.monotonic() - self._opened_at >= self.recovery_timeout:
                    self._state = self.HALF_OPEN
                    return True
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._state = self.CLOSED

    def record_failure(self) -> None:
        """记录一次失败；达到阈值（或半开试探失败）则打开熔断。"""
        with self._lock:
            self._failures += 1
            if self._state == self.HALF_OPEN or self._failures >= self.failure_threshold:
                self._state = self.OPEN
                self._opened_at = time.monotonic()

    def call(self, callable: Callable[[], T]) -> T:
        """在熔断保护下执行 callable：打开时快速失败，成功 / 失败自动更新状态。"""
        if not self.allow():
            raise CircuitBreakerOpen("熔断器已打开，服务暂时不可用，请稍后重试")
        try:
            result = callable()
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result


# ============================ 限流 ============================
class RateLimitExceeded(Exception):
    """限流触发（对应 HTTP 429）。"""


class RateLimiter:
    """令牌桶限流：按固定速率补充令牌，桶满则丢弃，无可用令牌时抛 429。"""

    def __init__(self, max_per_second: float = 20.0, capacity: int | None = None):
        self.rate = max(0.0, float(max_per_second))
        self.capacity = int(capacity) if capacity is not None else max(1, int(self.rate))
        self._tokens = float(self.capacity)
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last
        if elapsed > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
            self._last = now

    def try_acquire(self, tokens: int = 1) -> bool:
        """尝试取令牌；成功返回 True，桶内不足返回 False（不阻塞）。"""
        with self._lock:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def check(self, tokens: int = 1) -> None:
        """取令牌，桶内不足时抛 :class:`RateLimitExceeded`（HTTP 429）。"""
        if not self.try_acquire(tokens):
            raise RateLimitExceeded("请求过于频繁，请稍后再试")


# ============================ 纯 ASGI 限流中间件 ============================
class RateLimitMiddleware:
    """纯 ASGI 限流中间件：按客户端 IP 令牌桶限流，超限直接返回 429。

    不缓冲响应体，对 StreamingResponse / SSE 无副作用；
    与 PrometheusMiddleware 一样直接挂在 ASGI 层。
    """

    def __init__(
        self,
        app,
        max_per_second: float = 20.0,
        capacity: int | None = None,
        exempt: tuple[str, ...] = (),
        max_ips: int = 4096,
        key_header: str = "",
        global_max_per_second: float = 0.0,
    ):
        self.app = app
        self._rate = max_per_second
        self._capacity = capacity
        self._exempt = tuple(exempt)
        self._max_ips = max(1, int(max_ips))
        # 按用户限流：从请求头取身份（如 x-user-id），缺失时才退回 IP。
        # 反向代理后面所有用户共用一个 IP，只按 IP 限流等于给全站设了一个总上限。
        self._key_header = (key_header or "").strip().lower()
        # 全局限流：防止单用户伪造多个身份或身份缺失时把服务打满；<=0 表示不启用
        self._global = (
            RateLimiter(global_max_per_second, capacity=max(1, int(global_max_per_second)))
            if global_max_per_second and global_max_per_second > 0
            else None
        )
        self._limiters: dict[str, RateLimiter] = {}
        self._default = RateLimiter(max_per_second, capacity)
        self._lock = threading.Lock()

    @staticmethod
    def _client_ip(scope) -> str:
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        forwarded = headers.get(b"x-forwarded-for")
        if forwarded:
            return forwarded.split(b",")[0].strip().decode("latin-1", "ignore")
        client = scope.get("client")
        return client[0] if client else "unknown"

    def _client_key(self, scope) -> str:
        """限流键：优先用户身份头，其次 IP。"""
        if self._key_header:
            headers = {k.lower(): v for k, v in scope.get("headers", [])}
            raw = headers.get(self._key_header.encode("latin-1"))
            if raw:
                value = raw.decode("latin-1", "ignore").strip()
                if value:
                    return "u:" + value
        return "ip:" + self._client_ip(scope)

    def _limiter_for(self, ip: str) -> RateLimiter:
        with self._lock:
            limiter = self._limiters.get(ip)
            if limiter is None:
                if len(self._limiters) >= self._max_ips:
                    # IP 过多时复用全局限流器，避免内存无限增长
                    limiter = self._default
                else:
                    limiter = RateLimiter(self._rate, self._capacity)
                    self._limiters[ip] = limiter
            return limiter

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("path", "") in self._exempt:
            await self.app(scope, receive, send)
            return
        try:
            if self._global is not None:
                self._global.check()
            self._limiter_for(self._client_key(scope)).check()
        except RateLimitExceeded as exc:
            body = ('{"detail":"' + str(exc) + '"}').encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"retry-after", b"1"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)