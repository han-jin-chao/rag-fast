"""限流测试：按用户身份限流、全局限流、豁免路径、反向代理下的键选择。

背景：改造前按 IP 限流（20 req/s），反向代理后所有用户共用一个 IP，等于给全站设了
一个 20 req/s 的总上限；改造后优先用 X-User-Id 作为限流键，并加一层全局兜底。
"""

from __future__ import annotations

import asyncio

import pytest

from meter_kb.resilience import RateLimitMiddleware


class _OkApp:
    """最小 ASGI 应用：直接返回 200。"""

    def __init__(self):
        self.calls = 0

    async def __call__(self, scope, receive, send):
        self.calls += 1
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def _call(mw, path: str = "/chat", headers: list[tuple[bytes, bytes]] | None = None,
                client: tuple[str, int] = ("10.0.0.1", 1234)) -> int:
    scope = {
        "type": "http",
        "path": path,
        "headers": headers or [],
        "client": client,
    }
    status: dict = {}

    async def send(msg):
        if msg["type"] == "http.response.start":
            status["code"] = msg["status"]

    async def receive():  # pragma: no cover - 中间件不读 body
        return {"type": "http.request", "body": b"", "more_body": False}

    await mw(scope, receive, send)
    return status.get("code", 0)


def _run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- #
# 按用户限流
# --------------------------------------------------------------------------- #
def test_same_user_is_limited():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=1.0, capacity=1, key_header="x-user-id")
    h = [(b"x-user-id", b"u1")]
    assert _run(_call(mw, headers=h)) == 200
    assert _run(_call(mw, headers=h)) == 429


def test_different_users_do_not_share_bucket():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=1.0, capacity=1, key_header="x-user-id")
    assert _run(_call(mw, headers=[(b"x-user-id", b"u1")])) == 200
    assert _run(_call(mw, headers=[(b"x-user-id", b"u1")])) == 429
    # 另一个用户不受影响（改造前的按 IP 限流会在这里被误伤）
    assert _run(_call(mw, headers=[(b"x-user-id", b"u2")])) == 200


def test_missing_user_header_falls_back_to_ip():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=1.0, capacity=1, key_header="x-user-id")
    assert _run(_call(mw, client=("10.0.0.9", 1))) == 200
    assert _run(_call(mw, client=("10.0.0.9", 1))) == 429
    # 不同 IP 各有各的桶
    assert _run(_call(mw, client=("10.0.0.10", 1))) == 200


def test_exempt_path_bypasses_limit():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=1.0, capacity=1, key_header="x-user-id",
                             exempt=("/health",))
    for _ in range(5):
        assert _run(_call(mw, path="/health")) == 200


# --------------------------------------------------------------------------- #
# 全局限流
# --------------------------------------------------------------------------- #
def test_global_limit_blocks_across_users():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=100.0, capacity=100, key_header="x-user-id",
                             global_max_per_second=1.0)
    assert _run(_call(mw, headers=[(b"x-user-id", b"u1")])) == 200
    # 换用户也不能突破全站总上限（防止伪造多个身份）
    assert _run(_call(mw, headers=[(b"x-user-id", b"u2")])) == 429


def test_global_disabled_by_default():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=100.0, capacity=100)
    for i in range(5):
        assert _run(_call(mw, headers=[(b"x-user-id", f"u{i}".encode())])) == 200


def test_rate_limit_response_has_retry_after():
    app = _OkApp()
    mw = RateLimitMiddleware(app, max_per_second=1.0, capacity=1, key_header="x-user-id")

    captured: dict = {}

    async def send(msg):
        if msg["type"] == "http.response.start":
            captured["status"] = msg["status"]
            captured["headers"] = dict(msg["headers"])

    async def receive():  # pragma: no cover
        return {"type": "http.request", "body": b"", "more_body": False}

    h = [(b"x-user-id", b"u1")]
    _run(_call(mw, headers=h))
    scope = {"type": "http", "path": "/chat", "headers": h, "client": ("1.1.1.1", 1)}
    asyncio.run(mw(scope, receive, send))

    assert captured["status"] == 429
    assert captured["headers"][b"retry-after"] == b"1"
