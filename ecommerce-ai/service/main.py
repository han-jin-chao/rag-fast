"""工业品垂直 AI 销售服务平台（项目B）API 入口。

- 项目根路径探测：Windows 开发环境与 Linux 容器分别定位 ecommerce-ai/
- 启动时初始化全局状态（索引 / 单 Agent / 多 Agent 图 / MCP）
- 路由：
    /api/chat/stream       单 Agent / 多 Agent 流式问答（SSE）
    /api/catalog/...       商品 / 素材 / 销售记录查询
    /api/health /api/mcp/status /api/graph /api/ingest

运行：
    cd ecommerce-ai && python -m uvicorn service.main:app --host 0.0.0.0 --port 8002
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

# 项目根路径探测：保证无论工作目录在哪都能 import ecom_kb / service
_cwd = Path.cwd().resolve()
if (_cwd / "ecom_kb").is_dir():
    _root = _cwd
elif (_cwd / "ecommerce-ai" / "ecom_kb").is_dir():
    _root = _cwd / "ecommerce-ai"
elif _cwd.name == "ecommerce-ai":
    _root = _cwd
else:
    raise RuntimeError(
        "无法定位项目根：请在 ecommerce-ai/ 目录下运行，或确认目录结构完整"
    )
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from fastapi import FastAPI

from ecom_kb.observability import install_metrics_middleware, setup_tracing

from .app_state import state
from .routers import benchmark, catalog, chat, eval, harness, mcp, metrics, ops, quality, rag_guard, registry, skills
from .security import InternalAuthMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_tracing()  # 可观测性：未配置 OTEL 端点时降级 no-op
    await state.startup(_root)
    try:
        yield
    finally:
        state.shutdown()


app = FastAPI(
    title="工业品垂直 AI 销售服务平台",
    version="0.1.0",
    description="项目B：多 Agent + MCP 的工业品电商售前平台（AI 客服 / 素材 / 销售考核 / 商品维护）",
    lifespan=lifespan,
)

app.include_router(chat.router)
app.include_router(catalog.router)
app.include_router(ops.router)
app.include_router(registry.router)
app.include_router(eval.router)
app.include_router(metrics.router)
app.include_router(benchmark.router)
app.include_router(quality.router)
app.include_router(mcp.router)
app.include_router(rag_guard.router)
app.include_router(skills.router)
app.include_router(harness.router)

# 内部鉴权：AI_INTERNAL_TOKEN 非空时，非白名单请求需带 X-Internal-Token / Bearer（纯 ASGI，兼容 SSE）
app.add_middleware(InternalAuthMiddleware)

# 可观测性：HTTP 请求总数 / 错误数中间件（纯 ASGI，兼容 SSE 流式）
install_metrics_middleware(app)


@app.get("/")
def root() -> dict:
    return {
        "service": "ecommerce-ai",
        "status": "running",
        "graph": "/api/graph",
        "health": "/api/health",
    }


@app.get("/health")
def health() -> dict:
    """标准健康检查（容器 / 探针）：免鉴权，风格与 /api/health 一致。"""
    return {"status": "ok", "version": app.version}
