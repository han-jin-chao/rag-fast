"""AI 服务共享密钥鉴权：全局中间件 + 敏感路由依赖。

环境变量 AI_INTERNAL_TOKEN：
  · 为空（默认）→ 开发模式，所有请求放行，启动时打印一次警告；
  · 非空 → 除白名单外，请求必须携带 X-Internal-Token 或
    Authorization: Bearer <token>，否则返回 401。

白名单：/health、/metrics（含子路径）、/docs、/openapi.json。
"""

import hmac
import os

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

# 无需鉴权的路径
WHITELIST_EXACT = frozenset({"/health", "/metrics", "/docs", "/openapi.json"})
WHITELIST_PREFIX = ("/metrics/", "/docs/")

_UNAUTHORIZED_DETAIL = "缺少或无效的内部访问令牌"


def internal_token() -> str:
    """当前生效的共享密钥；空字符串表示开发模式。"""
    return (os.environ.get("AI_INTERNAL_TOKEN", "") or "").strip()


def _whitelisted(path: str) -> bool:
    return path in WHITELIST_EXACT or path.startswith(WHITELIST_PREFIX)


def _provided_token(request: Request) -> str:
    header = (request.headers.get("X-Internal-Token") or "").strip()
    if header:
        return header
    auth = (request.headers.get("Authorization") or "").strip()
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return ""


def is_authorized(request: Request) -> bool:
    """校验请求是否携带正确的内部令牌；未配置密钥时视为通过（开发模式）。"""
    expected = internal_token()
    if not expected:
        return True
    provided = _provided_token(request)
    return bool(provided) and hmac.compare_digest(provided.encode(), expected.encode())


def require_internal(request: Request) -> None:
    """FastAPI 依赖：敏感路由（ingest / delete / config）显式校验内部令牌。"""
    if not is_authorized(request):
        raise HTTPException(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            detail=_UNAUTHORIZED_DETAIL,
        )


class InternalTokenMiddleware:
    """全局鉴权中间件（纯 ASGI，不缓冲响应，兼容 SSE 流式输出）。"""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        if _whitelisted(request.url.path) or is_authorized(request):
            await self.app(scope, receive, send)
        else:
            await JSONResponse(
                {"detail": _UNAUTHORIZED_DETAIL},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)


if not internal_token():
    print(
        "[安全] 未设置 AI_INTERNAL_TOKEN：AI 服务鉴权已关闭（开发模式）。"
        "生产部署必须设置该环境变量。",
        flush=True,
    )