"""AI 桥接服务入口：FastAPI 包装 meter_kb，供 Spring Boot 后端调用。

启动（本目录下）：
  python -X utf8 main.py        # 监听 0.0.0.0:8001
"""

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# 项目根：从 main.py 向上找包含 meter_kb 包的目录（本地与容器布局都兼容）
#   本地：rag-fast/meter-kb-platform/ai-service/main.py → 根是 rag-fast
#   容器：/app/ai-service/main.py，meter_kb 拷在 /app → 根是 /app
PROJECT_ROOT = Path(__file__).resolve().parent
while PROJECT_ROOT != PROJECT_ROOT.parent and not (PROJECT_ROOT / "meter_kb").is_dir():
    PROJECT_ROOT = PROJECT_ROOT.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
# meter_kb 的 DOCS_DIR / MEMORY_DIR 是相对路径，统一切到项目根运行
os.chdir(PROJECT_ROOT)

from fastapi import FastAPI  # noqa: E402  须先设置 sys.path 再导入

from app_state import state  # noqa: E402
from meter_kb.observability import PrometheusMiddleware  # noqa: E402
from routers import (  # noqa: E402
    attachment,
    agents,
    benchmark,
    bid_review,
    chat,
    config as config_router,
    device,
    eval as eval_router,
    eval_ragas as eval_ragas_router,
    knowledge,
    mcp as mcp_router,
    metrics,
    ops,
    quality,
    session,
    skills,
    token as token_router,
    trace,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：初始化 LLM / Embedding / 索引 / 记忆 / MCP / 双模式 agent（重量级，只做一次）
    await state.startup(PROJECT_ROOT)
    yield
    state.shutdown()


app = FastAPI(title="meter-kb AI service", lifespan=lifespan)
# 可观测性：请求总数 / 错误数埋点（纯 ASGI，兼容 SSE 流式）
app.add_middleware(PrometheusMiddleware)
app.include_router(attachment.router)
app.include_router(chat.router)
app.include_router(session.router)
app.include_router(knowledge.router)
app.include_router(eval_router.router)
app.include_router(eval_ragas_router.router)
app.include_router(bid_review.router)
app.include_router(skills.router)
app.include_router(mcp_router.router)
app.include_router(token_router.router)
app.include_router(config_router.router)
app.include_router(agents.router)
app.include_router(ops.router)
app.include_router(device.router)
app.include_router(metrics.router)
app.include_router(benchmark.router)
app.include_router(quality.router)
app.include_router(trace.router)


@app.get("/health")
def health():
    mcp = state.mcp
    return {
        "status": "ok",
        "modes": list(state.agents),
        "mcp": None if mcp is None else mcp.status(),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
