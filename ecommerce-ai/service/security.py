"""AI 服务内部鉴权（项目B）：共享密钥中间件 + 依赖。

背景：AI 服务（FastAPI，8002）此前零鉴权，任意来源可调用入库 / 评测 / 治理写接口。
本模块提供一层轻量共享密钥校验：

- 环境变量 ``AI_INTERNAL_TOKEN``：非空时启用校验；为空 = 开发模式（放行并警告一次）。
- 请求头二选一：``X-Internal-Token: <token>`` 或 ``Authorization: Bearer <token>``。
- 白名单：``/api/health``、``/api/metrics``、``/docs``、``/openapi.json``
  （及其子路径，覆盖 /docs/oauth2-redirect、/api/metrics/summary 等）。
- ``require_internal()``：供敏感写路由（ingest / eval / registry 写接口）显式声明。

设计要点：
  · 中间件为纯 ASGI 实现，不缓冲响应体，兼容 SSE 流式问答；
  · 密钥比较用 ``hmac.compare_digest`` 常量时间比较；
  · 仅新增，不改动任何既有路由。
"""

from __future__ import annotations

import hmac
import os
import warnings

from fastapi import Header, HTTPException

# 免鉴权白名单（精确匹配，或作为前缀匹配子路径）
# 注意：_whitelist 使用「精确 == 或前缀 + '/'」匹配，因此 /health 不会误匹配 /healthz；
# 容器 / K8s 探针常用标准 /health、/healthz、/ready，需一并放行，避免被误判为不可用。
WHITELIST_PATHS: tuple[str, ...] = (
    "/health",
    "/healthz",
    "/ready",
    "/api/health",
    "/api/metrics",
    "/docs",
    "/openapi.json",
)

_warned_dev_mode = False


def internal_token() -> str:
    """读取共享密钥；为空表示开发模式（不校验）。"""
    return (os.environ.get("AI_INTERNAL_TOKEN") or "").strip()


def _is_whitelisted(path: str) -> bool:
    for item in WHITELIST_PATHS:
        if path == item or path.startswith(item + "/"):
            return True
    return False


def _extract_token(headers: dict) -> str | None:
    """从请求头提取 token：优先 X-Internal-Token，其次 Authorization: Bearer。"""
    token = headers.get("x-internal-token")
    if token:
        return token.strip()
    auth = headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _match(provided: str | None, expected: str) -> bool:
    return bool(provided) and hmac.compare_digest(provided, expected)


def _warn_dev_mode_once() -> None:
    global _warned_dev_mode
    if _warned_dev_mode:
        return
    _warned_dev_mode = True
    warnings.warn(
        "AI_INTERNAL_TOKEN 未设置：AI 服务内部鉴权已关闭（开发模式）。"
        "生产部署请务必设置该环境变量。",
        RuntimeWarning,
        stacklevel=2,
    )


class InternalAuthMiddleware:
    """纯 ASGI 中间件：非白名单请求需携带匹配的内部令牌，否则 401。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        expected = internal_token()
        if not expected:
            _warn_dev_mode_once()
            await self.app(scope, receive, send)
            return

        if _is_whitelisted(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        if _match(_extract_token(headers), expected):
            await self.app(scope, receive, send)
            return

        await _reject_401(send)


async def _reject_401(send) -> None:
    body = '{"detail":"内部鉴权失败"}'.encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def require_internal(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
    authorization: str | None = Header(default=None),
) -> None:
    """敏感路由依赖：启用鉴权时要求 X-Internal-Token / Bearer 匹配，否则 401。

    用法：``@router.post("/ingest", dependencies=[Depends(require_internal)])``
    """
    expected = internal_token()
    if not expected:
        return
    provided = x_internal_token
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not _match((provided or "").strip(), expected):
        raise HTTPException(status_code=401, detail="内部鉴权失败")