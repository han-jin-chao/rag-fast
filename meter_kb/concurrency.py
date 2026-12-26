"""并发舱壁（bulkhead）：限制同时执行的请求数，超出排队，排队超时快速失败。

设计意图
--------
RAG / Agent 接口单次耗时可能达到数十秒（检索、多轮模型调用、流式输出），
如果只按 IP 做令牌桶限流，仍可能有大量请求同时进入进程：每个请求都占着
协程、连接和内存，少数慢请求就能把整个进程拖垮。令牌桶控制的是「进入速率」，
舱壁控制的是「同时执行的数量」，两者互补。

取舍：
  · 不限并发（无限并发）实现最简单，但进程资源有限，慢请求会互相拖累，
    最终表现为全体超时，甚至 OOM。
  · 直接拒绝（无排队）最省心，但瞬时抖动会造成大量无谓的 503。
  · 本实现允许「有界排队」：空位时立即执行；无空位时进入 FIFO 队列，
    等待超过 queue_timeout 秒则快速失败（503），避免请求在进程内无限堆积。
    queue_timeout<=0 表示不允许排队，无空位立即失败。

实现要点：
  · 用 asyncio.Lock 保护状态，用 deque 保存等待者的 Future，保证先到先得；
    release 时把槽位直接交给等待最久的协程，而不是唤醒全部等待者再争抢。
  · 所有统计都在事件循环内更新（单线程 asyncio），无需线程锁；
    Bulkhead 可以在没有运行事件循环时被构造，锁在首次 acquire 时惰性创建。
  · ConcurrencyLimitMiddleware 是纯 ASGI 中间件，不依赖 Starlette / FastAPI
    类型，也不缓冲响应体，对 StreamingResponse / SSE 无副作用。
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import json
import time
from typing import AsyncIterator, Deque

__all__ = ["Bulkhead", "ConcurrencyLimitMiddleware", "Overloaded"]


class Overloaded(RuntimeError):
    """并发槽位不足且排队超时（或服务关闭）时抛出。

    属性：
      · limit：该舱壁的并发上限；
      · waiting：抛出时仍在排队的请求数。
    """

    def __init__(self, message: str = "服务繁忙，请稍后重试", limit: int = 0, waiting: int = 0):
        super().__init__(message)
        self.limit = int(limit)
        self.waiting = int(waiting)


class _Waiter:
    """排队中的等待者：一个 Future + 入队时间（用于统计等待时长）。"""

    __slots__ = ("future", "enqueued_at")

    def __init__(self) -> None:
        self.future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.enqueued_at: float = time.monotonic()


class Bulkhead:
    """有界并发舱壁：最多 limit 个请求同时执行，其余按 FIFO 排队。"""

    def __init__(self, limit: int, queue_timeout: float = 0.0, name: str = ""):
        self._limit = max(1, int(limit))
        self._queue_timeout = max(0.0, float(queue_timeout))
        self._name = name or ""
        self._active = 0
        self._acquired = 0
        self._rejected = 0
        self._double_release = 0
        self._total_wait_ms = 0.0
        self._max_wait_ms = 0.0
        self._wait_samples = 0
        self._waiters: Deque[_Waiter] = collections.deque()
        self._lock: asyncio.Lock | None = None
        self._closed = False

    # ------------------------------------------------------------------ #
    # 基础属性 / 统计
    # ------------------------------------------------------------------ #
    @property
    def limit(self) -> int:
        return self._limit

    @property
    def active(self) -> int:
        return self._active

    def snapshot(self) -> dict:
        """返回当前并发与排队统计（数值均为 int / float）。"""
        avg_wait = self._total_wait_ms / self._wait_samples if self._wait_samples else 0.0
        return {
            "name": self._name,
            "limit": self._limit,
            "active": self._active,
            "waiting": len(self._waiters),
            "acquired": self._acquired,
            "rejected": self._rejected,
            "totalWaitMs": round(self._total_wait_ms, 3),
            "maxWaitMs": round(self._max_wait_ms, 3),
            "avgWaitMs": round(avg_wait, 3),
            "doubleRelease": self._double_release,
        }

    def reset_stats(self) -> None:
        """清零统计计数（不影响当前 active / 排队中的请求）。"""
        self._acquired = 0
        self._rejected = 0
        self._double_release = 0
        self._total_wait_ms = 0.0
        self._max_wait_ms = 0.0
        self._wait_samples = 0

    # ------------------------------------------------------------------ #
    # 内部工具
    # ------------------------------------------------------------------ #
    def _ensure_lock(self) -> asyncio.Lock:
        # 惰性创建：允许在没有运行事件循环时构造 Bulkhead。
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    @staticmethod
    def _future_granted(future: asyncio.Future) -> bool:
        """Future 是否已被 release 成功交付（排除取消 / 异常两种情况）。"""
        if not future.done() or future.cancelled():
            return False
        return future.exception() is None

    @staticmethod
    def _elapsed_ms(waiter: _Waiter) -> float:
        return max(0.0, (time.monotonic() - waiter.enqueued_at) * 1000.0)

    def _record_wait_ms(self, wait_ms: float) -> None:
        wait_ms = max(0.0, float(wait_ms))
        self._total_wait_ms += wait_ms
        if wait_ms > self._max_wait_ms:
            self._max_wait_ms = wait_ms
        self._wait_samples += 1

    def _remove_waiter(self, waiter: _Waiter) -> None:
        try:
            self._waiters.remove(waiter)
        except ValueError:
            # 已经被 release 交付（弹出）或 aclose 清理，无需处理。
            pass

    def _handoff_locked(self) -> None:
        """把空出的槽位交给等待最久的等待者（FIFO）。"""
        while self._waiters:
            waiter = self._waiters.popleft()
            future = waiter.future
            if future.done():
                # 等待者已超时 / 被取消，跳过。
                continue
            self._active += 1
            self._acquired += 1
            self._record_wait_ms(self._elapsed_ms(waiter))
            future.set_result(None)
            return

    def _release_locked(self) -> None:
        if self._active <= 0:
            # 重复 release 只记 bug 计数，不抛异常、不让 active 变负。
            self._double_release += 1
            return
        self._active -= 1
        self._handoff_locked()

    # ------------------------------------------------------------------ #
    # 申请 / 归还
    # ------------------------------------------------------------------ #
    async def acquire(self) -> None:
        """申请一个槽位。

        无空位时进入 FIFO 队列；等待超过 queue_timeout 秒抛 :class:`Overloaded`。
        queue_timeout<=0 表示不允许排队：无空位立刻抛 :class:`Overloaded`。
        """
        lock = self._ensure_lock()
        async with lock:
            if self._closed:
                self._rejected += 1
                raise Overloaded(
                    "服务正在关闭，拒绝新的并发请求", self._limit, len(self._waiters)
                )
            # 队列为空且有空位：直接占用。
            if not self._waiters and self._active < self._limit:
                self._active += 1
                self._acquired += 1
                return
            if self._queue_timeout <= 0.0:
                self._rejected += 1
                raise Overloaded(
                    f"并发槽位已满（{self._active}/{self._limit}），且不允许排队",
                    self._limit,
                    len(self._waiters),
                )
            waiter = _Waiter()
            self._waiters.append(waiter)

        try:
            # shield：超时不由 wait_for 取消 Future，便于在下面精确判断
            # 「超时瞬间刚好拿到槽位」的竞态。
            await asyncio.wait_for(asyncio.shield(waiter.future), timeout=self._queue_timeout)
            return
        except asyncio.TimeoutError:
            if self._future_granted(waiter.future):
                return
            if waiter.future.done() and not waiter.future.cancelled():
                # 已被 aclose 拒绝（Future 带异常），原样抛出，避免重复计数。
                exc = waiter.future.exception()
                if exc is not None:
                    raise exc
                return
            async with lock:
                if self._future_granted(waiter.future):
                    return
                if waiter.future.done() and not waiter.future.cancelled():
                    exc = waiter.future.exception()
                    if exc is not None:
                        raise exc
                    return
                self._remove_waiter(waiter)
                waiter.future.cancel()
                self._record_wait_ms(self._elapsed_ms(waiter))
                self._rejected += 1
                raise Overloaded(
                    f"排队超时（>{self._queue_timeout:.3f}s），请稍后重试",
                    self._limit,
                    len(self._waiters),
                )
        except asyncio.CancelledError:
            # 调用方被取消（如客户端断开）：归还已交付的槽位，或从队列移除。
            async with lock:
                if self._future_granted(waiter.future):
                    self._release_locked()
                else:
                    self._remove_waiter(waiter)
                    waiter.future.cancel()
            raise

    def release(self) -> None:
        """归还槽位；active 为 0 时只累加 doubleRelease，不抛异常。"""
        self._release_locked()

    @contextlib.asynccontextmanager
    async def slot(self) -> AsyncIterator["Bulkhead"]:
        """``async with bh.slot(): ...`` —— 正常 / 异常路径都会归还槽位。"""
        await self.acquire()
        try:
            yield self
        finally:
            self.release()

    async def aclose(self) -> None:
        """服务关闭：唤醒并拒绝所有等待者（抛 :class:`Overloaded`）。"""
        self._closed = True
        lock = self._lock
        if lock is None:
            return
        async with lock:
            while self._waiters:
                waiter = self._waiters.popleft()
                future = waiter.future
                if future.done():
                    continue
                self._record_wait_ms(self._elapsed_ms(waiter))
                self._rejected += 1
                future.set_exception(
                    Overloaded("服务正在关闭，已拒绝排队中的请求", self._limit, 0)
                )


class ConcurrencyLimitMiddleware:
    """纯 ASGI 并发限制中间件：按路径分池（heavy / light），可选按 key 限并发。

    · 非 http scope 直接放行；
    · path 命中 exempt 直接放行（不占槽位）；
    · path 以 heavy_paths 任一项开头 → heavy 池，否则 light 池；
    · per_key_limit>0 时，heavy 请求还要额外占用「同一 key」的槽位；
    · 拿到槽位后调用下游 app，无论成功失败都释放；
    · 抛 Overloaded 时返回 503 + JSON body，不缓冲下游响应体。
    """

    def __init__(
        self,
        app,
        heavy_limit: int = 8,
        light_limit: int = 64,
        heavy_queue_timeout: float = 3.0,
        light_queue_timeout: float = 0.5,
        exempt: tuple[str, ...] = ("/health", "/metrics", "/metrics/summary"),
        heavy_paths: tuple[str, ...] = ("/chat", "/agents", "/benchmark", "/bid-review"),
        per_key_limit: int = 0,
        key_header: str = "x-user-id",
    ):
        self.app = app
        self.heavy = Bulkhead(heavy_limit, heavy_queue_timeout, "heavy")
        self.light = Bulkhead(light_limit, light_queue_timeout, "light")
        self._exempt = tuple(exempt)
        self._heavy_paths = tuple(heavy_paths)
        self._per_key_limit = max(0, int(per_key_limit))
        self._key_header = key_header.lower()
        self._heavy_queue_timeout = self.heavy._queue_timeout
        self._key_buckets: dict[str, Bulkhead] = {}
        self.rejected_total = 0
        _register(self)

    # ------------------------------------------------------------------ #
    # 路径 / key 判定
    # ------------------------------------------------------------------ #
    def _is_heavy(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self._heavy_paths)

    def _request_key(self, scope) -> str:
        target_bytes = self._key_header.encode("latin-1", "ignore")
        for name, value in scope.get("headers") or []:
            if isinstance(name, bytes):
                matched = name.lower() == target_bytes
            else:
                matched = str(name).lower() == self._key_header
            if matched:
                key = value.decode("latin-1", "ignore").strip() if isinstance(value, bytes) else str(value).strip()
                return key or "unknown"
        client = scope.get("client")
        if client:
            return str(client[0])
        return "unknown"

    def _bucket_for(self, key: str) -> Bulkhead:
        bucket = self._key_buckets.get(key)
        if bucket is None:
            bucket = Bulkhead(self._per_key_limit, self._heavy_queue_timeout, f"key:{key}")
            self._key_buckets[key] = bucket
        return bucket

    # ------------------------------------------------------------------ #
    # 503 响应
    # ------------------------------------------------------------------ #
    @staticmethod
    async def _send_overloaded(send, bulkhead: Bulkhead) -> None:
        snap = bulkhead.snapshot()
        body = json.dumps(
            {
                "detail": "服务繁忙，请稍后重试",
                "retryAfter": 1,
                "active": snap["active"],
                "limit": bulkhead.limit,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"retry-after", b"1"),
                    (b"x-reject-source", b"bulkhead"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    # ------------------------------------------------------------------ #
    # ASGI 入口
    # ------------------------------------------------------------------ #
    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "") or ""
        if path in self._exempt:
            await self.app(scope, receive, send)
            return

        is_heavy = self._is_heavy(path)
        pool = self.heavy if is_heavy else self.light

        try:
            await pool.acquire()
        except Overloaded:
            self.rejected_total += 1
            await self._send_overloaded(send, pool)
            return

        key_bucket: Bulkhead | None = None
        key_acquired = False
        try:
            if is_heavy and self._per_key_limit > 0:
                key_bucket = self._bucket_for(self._request_key(scope))
                try:
                    await key_bucket.acquire()
                    key_acquired = True
                except Overloaded:
                    self.rejected_total += 1
                    await self._send_overloaded(send, key_bucket)
                    return
            await self.app(scope, receive, send)
        finally:
            if key_acquired and key_bucket is not None:
                key_bucket.release()
            pool.release()

    # ------------------------------------------------------------------ #
    # 统计
    # ------------------------------------------------------------------ #
    def snapshot(self) -> dict:
        return {
            "heavy": self.heavy.snapshot(),
            "light": self.light.snapshot(),
            "rejectedTotal": self.rejected_total,
        }


# --------------------------------------------------------------------------- #
# 全局快照：供 /ops/concurrency 读取（只保留最近注册的几个实例）
# --------------------------------------------------------------------------- #
_INSTANCES: list[ConcurrencyLimitMiddleware] = []


def _register(mw: ConcurrencyLimitMiddleware) -> None:
    _INSTANCES.append(mw)
    del _INSTANCES[:-4]


def concurrency_snapshot() -> dict:
    """最近注册的并发中间件快照；未注册时返回零值结构（不抛异常）。"""
    if not _INSTANCES:
        return {
            "heavy": {"name": "heavy", "limit": 0, "active": 0, "waiting": 0,
                      "acquired": 0, "rejected": 0, "totalWaitMs": 0.0,
                      "maxWaitMs": 0.0, "avgWaitMs": 0.0, "doubleRelease": 0},
            "light": {"name": "light", "limit": 0, "active": 0, "waiting": 0,
                      "acquired": 0, "rejected": 0, "totalWaitMs": 0.0,
                      "maxWaitMs": 0.0, "avgWaitMs": 0.0, "doubleRelease": 0},
            "rejectedTotal": 0,
        }
    return _INSTANCES[-1].snapshot()
