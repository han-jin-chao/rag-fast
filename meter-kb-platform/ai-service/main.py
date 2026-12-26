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

from fastapi import Depends, FastAPI  # noqa: E402  须先设置 sys.path 再导入

from app_state import state  # noqa: E402
from meter_kb.concurrency import ConcurrencyLimitMiddleware  # noqa: E402
from meter_kb.config import AGENT_CONCURRENCY  # noqa: E402
from meter_kb.observability import PrometheusMiddleware, setup_tracing  # noqa: E402
from meter_kb.resilience import RateLimitMiddleware  # noqa: E402
from security import InternalTokenMiddleware, require_internal  # noqa: E402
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
    guardrails,
    harness,
    knowledge,
    loop_guard as loop_guard_router,
    mcp as mcp_router,
    metrics,
    ops,
    quality,
    rag_guard,
    search_structured,
    session,
    skills,
    token as token_router,
    trace,
    version,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：初始化 LLM / Embedding / 索引 / 记忆 / MCP / 双模式 agent（重量级，只做一次）
    # 可观测性：启用 OpenTelemetry TracerProvider（未安装 opentelemetry 时静默降级，不影响启动）
    setup_tracing()
    await state.startup(PROJECT_ROOT)
    yield
    await state.shutdown()


app = FastAPI(title="meter-kb AI service", lifespan=lifespan)

# 中间件顺序（Starlette：后 add 的在外层）：
#   Prometheus（最外，统计 429/503）→ 全局限流 + 按用户限流 → 并发舱壁 → 内部鉴权（最内）
#
# ① 内部鉴权：AI_INTERNAL_TOKEN 非空时，除白名单外所有请求必须携带令牌
app.add_middleware(InternalTokenMiddleware)
# ② 并发舱壁：重接口（/chat、/agents、/benchmark…）最多 N 个同时执行，排队超时返回 503；
#    轻接口单独一个池，避免被慢请求拖死。健康检查 / 指标不占槽位。
app.add_middleware(
    ConcurrencyLimitMiddleware,
    heavy_limit=AGENT_CONCURRENCY["heavy_limit"],
    light_limit=AGENT_CONCURRENCY["light_limit"],
    heavy_queue_timeout=AGENT_CONCURRENCY["heavy_queue_timeout"],
    light_queue_timeout=AGENT_CONCURRENCY["light_queue_timeout"],
    per_key_limit=AGENT_CONCURRENCY["per_user_heavy"],
    exempt=("/health", "/metrics", "/metrics/summary", "/docs", "/openapi.json"),
)
# ③ 限流：按用户（X-User-Id）令牌桶 + 全局兜底。
#    只按 IP 限流时，反向代理后面所有用户共用一个桶（等于全站 20 req/s），这里改为按身份。
app.add_middleware(
    RateLimitMiddleware,
    max_per_second=AGENT_CONCURRENCY["rate_per_user"],
    capacity=AGENT_CONCURRENCY["rate_burst"],
    key_header="x-user-id",
    global_max_per_second=AGENT_CONCURRENCY["global_rate"],
    exempt=("/health", "/metrics", "/metrics/summary", "/docs", "/openapi.json"),
)
# ④ 可观测性放最外层：429 / 503 也要计入请求数与错误数
app.add_middleware(PrometheusMiddleware)
app.include_router(attachment.router)
app.include_router(chat.router)
app.include_router(session.router)
app.include_router(knowledge.router, dependencies=[Depends(require_internal)])
app.include_router(eval_router.router)
app.include_router(eval_ragas_router.router)
app.include_router(harness.router)
app.include_router(bid_review.router)
app.include_router(skills.router)
app.include_router(mcp_router.router)
app.include_router(token_router.router)
app.include_router(config_router.router, dependencies=[Depends(require_internal)])
app.include_router(agents.router)
app.include_router(ops.router)
app.include_router(device.router)
app.include_router(metrics.router)
app.include_router(loop_guard_router.router)
app.include_router(benchmark.router)
app.include_router(quality.router)
app.include_router(rag_guard.router)
app.include_router(search_structured.router)
app.include_router(guardrails.router)
app.include_router(trace.router)
app.include_router(version.router)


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
