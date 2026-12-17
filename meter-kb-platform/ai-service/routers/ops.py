"""运维监控：全链路健康检查 / 入库进度 / 平台总览指标。

健康探测轻量化（TCP/HTTP，不依赖业务库），保证某个中间件挂掉时页面仍能打开并定位问题。
"""

import json
import socket
import time
import urllib.request
from pathlib import Path

from fastapi import APIRouter

from app_state import state
from meter_kb.config import MILVUS_URI, MSSQL, SEARXNG_BASE_URL

router = APIRouter(prefix="/ops", tags=["运维监控"])

_PROGRESS_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "ingest_progress.json"


def _tcp_probe(host: str, port: int, timeout: float = 2.0) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, int((time.perf_counter() - t0) * 1000), "可连接"
    except Exception as exc:  # noqa: BLE001
        return False, int((time.perf_counter() - t0) * 1000), f"{type(exc).__name__}: {exc}"


def _http_probe(url: str, timeout: float = 3.0) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "meter-kb-ops/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = getattr(resp, "status", 200)
            ok = 200 <= int(code) < 500
            return ok, int((time.perf_counter() - t0) * 1000), f"HTTP {code}"
    except Exception as exc:  # noqa: BLE001
        return False, int((time.perf_counter() - t0) * 1000), f"{type(exc).__name__}: {exc}"


def _uri_host_port(uri: str, default_port: int) -> tuple[str, int]:
    from urllib.parse import urlparse

    p = urlparse(uri if "://" in uri else f"http://{uri}")
    return p.hostname or "localhost", p.port or default_port


@router.get("/health")
def health() -> dict:
    """逐组件健康检查：Milvus / SQL Server / Redis / SearXNG / MCP / AI 服务自身。"""
    components: list[dict] = []

    host, port = _uri_host_port(MILVUS_URI, 19530)
    ok, ms, detail = _tcp_probe(host, port)
    components.append({"name": "Milvus", "status": "up" if ok else "down",
                       "latencyMs": ms, "detail": f"{host}:{port} {detail}"})

    ok, ms, detail = _tcp_probe(str(MSSQL["server"]), int(MSSQL["port"]))
    components.append({"name": "SQL Server", "status": "up" if ok else "down",
                       "latencyMs": ms, "detail": f"{MSSQL['server']}:{MSSQL['port']} {detail}"})

    import os

    redis_host = os.environ.get("OPS_REDIS_HOST", "localhost")
    redis_port = int(os.environ.get("OPS_REDIS_PORT", "6379"))
    ok, ms, detail = _tcp_probe(redis_host, redis_port)
    components.append({"name": "Redis", "status": "up" if ok else "down",
                       "latencyMs": ms, "detail": f"{redis_host}:{redis_port} {detail}"})

    ok, ms, detail = _http_probe(f"{SEARXNG_BASE_URL}/healthz")
    components.append({"name": "SearXNG", "status": "up" if ok else "down",
                       "latencyMs": ms, "detail": detail})

    mcp = state.mcp.status() if state.mcp else {"connected": False, "error": "未初始化"}
    components.append({
        "name": "MCP Server",
        "status": "up" if mcp.get("connected") else "degraded",
        "latencyMs": None,
        "detail": f"工具 {len(mcp.get('tools') or [])} 个；{mcp.get('error') or '已连接'}",
    })
    components.append({"name": "AI Service", "status": "up", "latencyMs": 0, "detail": "进程内自检正常"})

    down = [c["name"] for c in components if c["status"] == "down"]
    degraded = [c["name"] for c in components if c["status"] == "degraded"]
    overall = "down" if down else ("degraded" if degraded else "healthy")
    alerts = [f"{n} 不可用" for n in down] + [f"{n} 降级运行" for n in degraded]
    return {"overall": overall, "components": components, "alerts": alerts,
            "checkedAt": time.strftime("%Y-%m-%d %H:%M:%S")}


@router.get("/ingest/progress")
def ingest_progress() -> dict:
    """读取入库全链路进度文件（由 knowledge 路由在解析/索引阶段实时写入）。"""
    try:
        if _PROGRESS_PATH.exists():
            return json.loads(_PROGRESS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"stage": "unknown", "message": str(exc)}
    return {"running": False, "stage": "idle", "stageText": "空闲", "files": [], "parsed": 0, "total": 0}


@router.get("/overview")
def overview() -> dict:
    """平台总览：文档/向量规模、今日 Token、会话与评测数量。"""
    files = chunks = 0
    try:
        from meter_kb.index import get_indexed_file_names

        files = len(get_indexed_file_names())
        vs = state.index.vector_store
        stats = vs.client.get_collection_stats(vs.collection_name)
        chunks = int((stats or {}).get("row_count") or 0)
    except Exception:  # noqa: BLE001 索引未就绪时不阻断监控页
        pass

    token_today = calls = 0
    try:
        from meter_kb.token_meter.store import TokenStore

        store = TokenStore()
        daily = store.daily_series(days=1)
        if daily:
            token_today = int(daily[-1].get("totalTokens") or 0)
    except Exception:  # noqa: BLE001
        pass

    try:
        from meter_kb.ragas_eval import runner

        runs = len(runner.list_runs(None, 200))
    except Exception:  # noqa: BLE001
        runs = 0

    return {
        "documents": {"files": files, "chunks": chunks},
        "tokens": {"today": token_today},
        "evalRuns": runs,
        "health": health()["overall"],
    }
