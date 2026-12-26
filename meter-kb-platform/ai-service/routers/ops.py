"""运维监控：全链路健康检查 / 入库进度 / 平台总览指标。

健康探测轻量化（TCP/HTTP，不依赖业务库），保证某个中间件挂掉时页面仍能打开并定位问题。
"""

import json
import logging
import socket
import time
import urllib.request
from pathlib import Path

from fastapi import APIRouter

from app_state import state
from meter_kb.config import MILVUS_URI, MSSQL, SEARXNG_BASE_URL, TOKEN_METER

router = APIRouter(prefix="/ops", tags=["运维监控"])

logger = logging.getLogger(__name__)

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

    # 入库健康：读取最近一次入库进度，stage=error 时整体降级（不判 unhealthy，避免容器健康检查失败）
    progress = _read_ingest_progress()
    ingest_stage = str(progress.get("stage") or "idle")
    ingest = {
        "stage": ingest_stage,
        "running": bool(progress.get("running")),
        "lastError": (progress.get("message") or None) if ingest_stage == "error" else None,
    }

    down = [c["name"] for c in components if c["status"] == "down"]
    degraded = [c["name"] for c in components if c["status"] == "degraded"]
    overall = "down" if down else ("degraded" if degraded else "healthy")
    alerts = [f"{n} 不可用" for n in down] + [f"{n} 降级运行" for n in degraded]
    issues = list(alerts)
    if ingest_stage == "error":
        if overall == "healthy":
            overall = "degraded"
        issues.append("最近一次知识入库失败")
    return {"overall": overall, "components": components, "ingest": ingest,
            "alerts": alerts, "issues": issues,
            "checkedAt": time.strftime("%Y-%m-%d %H:%M:%S")}


def _read_ingest_progress() -> dict:
    """读入库进度文件；缺失返回 idle 兜底，损坏时返回 unknown（供 /health 与 /ingest/progress 共用）。"""
    try:
        if _PROGRESS_PATH.exists():
            return json.loads(_PROGRESS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"stage": "unknown", "running": False, "message": str(exc)}
    return {"running": False, "stage": "idle", "stageText": "空闲", "files": [],
            "parsed": 0, "total": 0}


@router.get("/ingest/progress")
def ingest_progress() -> dict:
    """读取入库全链路进度文件（由 knowledge 路由在解析/索引阶段实时写入）。"""
    return _read_ingest_progress()


@router.get("/concurrency")
def concurrency_status() -> dict:
    """并发舱壁实时状态：heavy / light 两池的活跃数、排队数、累计拒绝与等待分位。

    运维页 / 告警可据此判断"是当前真的忙，还是被限流误伤"。
    """
    from meter_kb.concurrency import concurrency_snapshot
    from meter_kb.config import AGENT_CONCURRENCY

    snap = concurrency_snapshot()
    snap["config"] = dict(AGENT_CONCURRENCY)
    return snap


@router.get("/quota")
def quota_status(user_id: str = "") -> dict:
    """配额闸门运行态：RPM/TPM 窗口计数、预扣账本、在飞并发与当前策略。

    传 `user_id` 时额外返回该用户的 rpm/tpm 窗口快照（排查"为什么没被限"）。
    """
    from services.quota_gate import get_gate

    snap = get_gate().snapshot()
    if user_id:
        counter = get_gate().counter
        window = float(snap["policy"]["windowS"])
        snap["user"] = {
            "userId": user_id,
            "rpm": counter.snapshot(f"rpm:{user_id}", window),
            "tpm": counter.snapshot(f"tpm:{user_id}", window),
            "rpmUsed": counter.used(f"rpm:{user_id}", window),
        }
    return snap


@router.get("/overview")
def overview() -> dict:
    """平台总览：文档/向量规模、Token 消耗、MCP 状态、评测与中间件健康。"""
    files = chunks = pending = 0
    try:
        from meter_kb.index import get_indexed_file_names

        files = len(get_indexed_file_names())
        vs = state.index.vector_store
        stats = vs.client.get_collection_stats(vs.collection_name)
        chunks = int((stats or {}).get("row_count") or 0)
    except Exception:  # noqa: BLE001 索引未就绪时不阻断监控页
        pass
    try:
        pending = sum(
            1 for r in state.knowledge_store.list_records() if not r.ingested
        )
    except Exception:  # noqa: BLE001
        pass

    token = {"today": 0, "week": 0, "month": 0, "calls": 0, "cacheHits": 0,
             "cacheHitRate": 0, "prompt": 0, "completion": 0}
    try:
        from meter_kb.token_meter.store import TokenStore

        store = TokenStore(TOKEN_METER["db_path"])
        s1 = store.summary(days=1)
        s7 = store.summary(days=7)
        s30 = store.summary(days=30)
        calls = int(s30.get("calls") or 0)
        hits = int(s30.get("cacheHits") or 0)
        token = {
            "today": int(s1.get("totalTokens") or 0),
            "week": int(s7.get("totalTokens") or 0),
            "month": int(s30.get("totalTokens") or 0),
            "calls": calls,
            "cacheHits": hits,
            "cacheHitRate": round(hits / calls, 4) if calls else 0,
            "prompt": int(s30.get("promptTokens") or 0),
            "completion": int(s30.get("completionTokens") or 0),
        }
    except Exception as exc:  # noqa: BLE001 统计失败降级为 0，不阻断监控页
        logger.warning("读取 Token 统计失败（降级为 0）：%s: %s", type(exc).__name__, exc)

    mcp = state.mcp.status() if state.mcp else {
        "connected": False, "tools": [], "error": "MCP 未初始化"
    }

    eval_info = {"runs": 0, "latestPassRate": None, "cases": 0}
    try:
        from meter_kb.ragas_eval import runner

        runs = runner.list_runs(None, 200)
        eval_info["runs"] = len(runs)
        for r in runs:
            if r.get("pass_rate") is not None:
                eval_info["latestPassRate"] = r.get("pass_rate")
                eval_info["cases"] = r.get("case_count") or 0
                break
    except Exception:  # noqa: BLE001
        pass

    return {
        "documents": {"files": files, "chunks": chunks, "pending": pending},
        "token": token,
        "mcp": mcp,
        "eval": eval_info,
        "health": health()["overall"],
    }
