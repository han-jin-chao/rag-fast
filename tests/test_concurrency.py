"""测试 meter_kb.concurrency：并发舱壁与纯 ASGI 并发限制中间件。

覆盖：
  · 顺序 acquire/release 与统计；
  · 不允许排队时的立即拒绝；
  · FIFO 排队、等待时长统计；
  · 排队超时；
  · slot() 上下文管理器（正常 / 异常路径）；
  · 重复 release；
  · 中间件：非 http 放行、exempt 放行、heavy 503、light 隔离、按 key 限并发；
  · aclose() 唤醒并拒绝等待者。

只依赖 pytest + 标准库 asyncio.run，不依赖 pytest-asyncio 插件。
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from meter_kb.concurrency import Bulkhead, ConcurrencyLimitMiddleware, Overloaded


async def _wait_for(predicate, timeout: float = 2.0) -> None:
    """轮询等待条件成立，避免依赖固定 sleep。"""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("等待条件超时")
        await asyncio.sleep(0.005)


# --------------------------------------------------------------------------- #
# Bulkhead 基础行为
# --------------------------------------------------------------------------- #
def test_sequential_acquire_release():
    async def main():
        bh = Bulkhead(2, name="basic")
        await bh.acquire()
        snap = bh.snapshot()
        assert snap["active"] == 1
        assert snap["acquired"] == 1
        assert snap["limit"] == 2
        assert snap["name"] == "basic"

        bh.release()
        snap = bh.snapshot()
        assert snap["active"] == 0
        assert snap["acquired"] == 1
        assert snap["doubleRelease"] == 0

    asyncio.run(main())


def test_no_queue_immediate_reject():
    async def main():
        bh = Bulkhead(1, queue_timeout=0.0)
        await bh.acquire()
        with pytest.raises(Overloaded) as exc_info:
            await bh.acquire()
        assert exc_info.value.limit == 1
        assert exc_info.value.waiting == 0
        assert bh.snapshot()["rejected"] == 1
        assert bh.snapshot()["active"] == 1
        bh.release()

    asyncio.run(main())


def test_queue_fifo_and_wait_time():
    async def main():
        bh = Bulkhead(1, queue_timeout=0.5)
        await bh.acquire()
        order: list[int] = []

        async def worker(index: int) -> None:
            await bh.acquire()
            order.append(index)
            await asyncio.sleep(0.005)
            bh.release()

        tasks = [asyncio.create_task(worker(i)) for i in range(3)]
        await _wait_for(lambda: bh.snapshot()["waiting"] == 3)

        bh.release()
        await asyncio.gather(*tasks)

        assert order == [0, 1, 2]
        snap = bh.snapshot()
        # 排队等待不足 1ms 时整数毫秒会截断为 0，这里只断言不为负；
        # 「等待时间确实被记账」由 test_queue_wait_time_is_recorded 用可控延迟验证。
        assert snap["totalWaitMs"] >= 0
        assert snap["acquired"] == 4  # 1 次直接 + 3 次排队交付
        assert snap["rejected"] == 0
        assert snap["active"] == 0
        assert snap["waiting"] == 0

    asyncio.run(main())


def test_queue_wait_time_is_recorded():
    """排队等待超过数十毫秒时，totalWaitMs 必须如实累计（避免整数截断导致假绿）。"""

    async def main():
        bh = Bulkhead(1, queue_timeout=1.0)
        await bh.acquire()

        async def worker() -> None:
            await bh.acquire()
            bh.release()

        task = asyncio.create_task(worker())
        await _wait_for(lambda: bh.snapshot()["waiting"] == 1)
        await asyncio.sleep(0.05)
        bh.release()
        await task

        snap = bh.snapshot()
        assert snap["totalWaitMs"] >= 40, snap

    asyncio.run(main())


def test_queue_timeout():
    async def main():
        bh = Bulkhead(1, queue_timeout=0.05)
        await bh.acquire()

        async def hold() -> None:
            await asyncio.sleep(0.2)
            bh.release()

        holder = asyncio.create_task(hold())
        start = time.monotonic()
        with pytest.raises(Overloaded) as exc_info:
            await bh.acquire()
        elapsed = time.monotonic() - start

        assert elapsed >= 0.04
        assert exc_info.value.limit == 1
        snap = bh.snapshot()
        assert snap["rejected"] == 1
        assert snap["waiting"] == 0
        assert snap["totalWaitMs"] >= 40.0
        await holder

    asyncio.run(main())


def test_slot_context_manager_releases_on_success_and_error():
    async def main():
        bh = Bulkhead(1, queue_timeout=0.0)

        async with bh.slot():
            assert bh.snapshot()["active"] == 1
        assert bh.snapshot()["active"] == 0

        with pytest.raises(ValueError):
            async with bh.slot():
                assert bh.snapshot()["active"] == 1
                raise ValueError("boom")
        assert bh.snapshot()["active"] == 0
        assert bh.snapshot()["doubleRelease"] == 0

    asyncio.run(main())


def test_double_release_ignored():
    async def main():
        bh = Bulkhead(1)
        bh.release()
        snap = bh.snapshot()
        assert snap["doubleRelease"] == 1
        assert snap["active"] == 0

        await bh.acquire()
        bh.release()
        bh.release()
        snap = bh.snapshot()
        assert snap["active"] == 0
        assert snap["doubleRelease"] == 2

    asyncio.run(main())


def test_reset_stats():
    async def main():
        bh = Bulkhead(1, queue_timeout=0.0)
        await bh.acquire()
        with pytest.raises(Overloaded):
            await bh.acquire()
        bh.reset_stats()
        snap = bh.snapshot()
        assert snap["acquired"] == 0
        assert snap["rejected"] == 0
        assert snap["active"] == 1  # 只清统计，不影响当前占用
        bh.release()

    asyncio.run(main())


# --------------------------------------------------------------------------- #
# 中间件
# --------------------------------------------------------------------------- #
def _scope(path: str, headers=None, type_: str = "http", client=("10.0.0.1", 1234)):
    return {
        "type": type_,
        "path": path,
        "headers": list(headers or []),
        "client": client,
    }


async def _run(mw, scope):
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await mw(scope, receive, send)
    return sent


def _start_message(sent):
    return next(m for m in sent if m["type"] == "http.response.start")


def _body_bytes(sent) -> bytes:
    return b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


class _RecordingApp:
    def __init__(self, on_call=None):
        self.calls = 0
        self.on_call = on_call

    async def __call__(self, scope, receive, send):
        self.calls += 1
        if self.on_call is not None:
            await self.on_call(scope)
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.body", "body": b"ok"})


def test_middleware_non_http_passthrough():
    async def main():
        app = _RecordingApp()
        mw = ConcurrencyLimitMiddleware(app)
        sent = await _run(mw, _scope("/", type_="lifespan"))
        assert app.calls == 1
        assert _start_message(sent)["status"] == 200
        assert mw.heavy.snapshot()["active"] == 0

    asyncio.run(main())


def test_middleware_exempt_path_passthrough():
    async def main():
        app = _RecordingApp()
        mw = ConcurrencyLimitMiddleware(app, heavy_limit=1, heavy_queue_timeout=0.0)
        await mw.heavy.acquire()

        sent = await _run(mw, _scope("/health"))
        assert app.calls == 1
        assert _start_message(sent)["status"] == 200
        # exempt 不占槽位：heavy 仍只有我们手动占用的 1 个
        snap = mw.heavy.snapshot()
        assert snap["active"] == 1
        assert snap["acquired"] == 1
        mw.heavy.release()

    asyncio.run(main())


def test_middleware_heavy_rejected_with_503():
    async def main():
        app = _RecordingApp()
        mw = ConcurrencyLimitMiddleware(app, heavy_limit=1, heavy_queue_timeout=0.0)
        await mw.heavy.acquire()

        sent = await _run(mw, _scope("/chat"))
        start = _start_message(sent)
        assert start["status"] == 503
        headers = dict(start["headers"])
        assert headers[b"retry-after"] == b"1"
        assert headers[b"content-type"] == b"application/json"
        assert int(headers[b"content-length"]) == len(_body_bytes(sent))

        data = json.loads(_body_bytes(sent))
        assert data["retryAfter"] == 1
        assert data["limit"] == 1
        assert data["detail"] == "服务繁忙，请稍后重试"
        assert app.calls == 0
        assert mw.rejected_total == 1

        mw.heavy.release()

    asyncio.run(main())


def test_middleware_light_not_blocked_by_heavy():
    async def main():
        app = _RecordingApp()
        mw = ConcurrencyLimitMiddleware(app, heavy_limit=1, heavy_queue_timeout=0.0)
        await mw.heavy.acquire()

        sent = await _run(mw, _scope("/retriever/query"))
        assert _start_message(sent)["status"] == 200
        assert app.calls == 1
        assert mw.heavy.snapshot()["active"] == 1
        assert mw.light.snapshot()["active"] == 0

        mw.heavy.release()

    asyncio.run(main())


def test_middleware_per_key_limit():
    async def main():
        first_started = asyncio.Event()
        allow_first = asyncio.Event()
        state = {"calls": 0}

        async def on_call(scope):
            state["calls"] += 1
            if state["calls"] == 1:
                first_started.set()
                await allow_first.wait()

        app = _RecordingApp(on_call)
        mw = ConcurrencyLimitMiddleware(
            app,
            heavy_limit=5,
            light_limit=10,
            heavy_queue_timeout=0.0,
            per_key_limit=1,
        )

        first = asyncio.create_task(
            _run(mw, _scope("/chat", [(b"x-user-id", b"alice")]))
        )
        await asyncio.wait_for(first_started.wait(), timeout=2.0)

        second = await _run(mw, _scope("/chat", [(b"x-user-id", b"alice")]))
        assert _start_message(second)["status"] == 503

        third = await _run(mw, _scope("/chat", [(b"x-user-id", b"bob")]))
        assert _start_message(third)["status"] == 200

        allow_first.set()
        first_sent = await first
        assert _start_message(first_sent)["status"] == 200
        assert mw.rejected_total == 1
        assert app.calls == 2

    asyncio.run(main())


# --------------------------------------------------------------------------- #
# 关闭
# --------------------------------------------------------------------------- #
def test_aclose_rejects_waiters():
    async def main():
        bh = Bulkhead(1, queue_timeout=5.0)
        await bh.acquire()
        errors: list[Overloaded] = []

        async def waiter() -> None:
            try:
                await bh.acquire()
            except Overloaded as exc:  # noqa: PERF203 - 仅测试断言
                errors.append(exc)

        task = asyncio.create_task(waiter())
        await _wait_for(lambda: bh.snapshot()["waiting"] == 1)

        await bh.aclose()
        await asyncio.wait_for(task, timeout=2.0)

        assert len(errors) == 1
        assert errors[0].limit == 1
        snap = bh.snapshot()
        assert snap["rejected"] == 1
        assert snap["waiting"] == 0

        # 关闭后新请求也被拒绝
        with pytest.raises(Overloaded):
            await bh.acquire()

    asyncio.run(main())
