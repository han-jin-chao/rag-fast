"""压测结果可视化路由：读取仓库 benchmark/results/*.json 聚合成图表友好结构。

  GET /benchmark/results   压测结果聚合（series 逐条 + summary 汇总）

benchmark 目录在仓库根，本地与容器布局不同，按候选路径依次探测；
找不到目录或没有可解析文件时返回空数组，不影响服务本身。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/benchmark", tags=["压测可视化"])


def _candidate_results_dirs() -> list[Path]:
    """benchmark/results 的候选目录：本地仓库根、容器 /app、DOCS_DIR 推导。"""
    candidates: list[Path] = []
    # 本地：rag-fast/meter-kb-platform/ai-service/routers/benchmark.py → parents[3] 即仓库根
    try:
        candidates.append(Path(__file__).resolve().parents[3] / "benchmark" / "results")
    except Exception:  # noqa: BLE001 路径层级异常时跳过该候选
        pass
    # 容器：benchmark 挂在 /app 下
    candidates.append(Path("/app/benchmark/results"))
    # 从 DOCS_DIR 推导仓库根（main.py 启动时已 chdir 到仓库根）
    try:
        from meter_kb.config import DOCS_DIR

        candidates.append(Path(DOCS_DIR).resolve().parents[1] / "benchmark" / "results")
    except Exception:  # noqa: BLE001
        pass
    return candidates


def _find_results_dir() -> Path | None:
    for d in _candidate_results_dirs():
        if d.is_dir():
            return d
    return None


def _num(value, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _load_one(path: Path) -> dict | None:
    """把单份压测结果 JSON 归一化成图表字段；解析失败返回 None 跳过。"""
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001 单文件损坏不影响其余结果
        return None
    if not isinstance(data, dict):
        return None

    latency = data.get("latency_ms") or {}
    if not isinstance(latency, dict):
        latency = {}
    requests = _num(data.get("requests"), 0.0) or 0.0
    failed = _num(data.get("failed"), 0.0)
    success = _num(data.get("success"))
    if success is None and requests:
        success = requests - (failed or 0.0)

    return {
        "file": path.name,
        "concurrency": _num(data.get("concurrency"), 0.0),
        "requests": requests,
        "success": success,
        "failed": failed,
        "rps": _num(data.get("rps")),
        "avgMs": _num(latency.get("mean")),
        "p50": _num(latency.get("p50")),
        "p95": _num(latency.get("p95")),
        "p99": _num(latency.get("p99")),
    }


@router.get("/results", summary="压测结果聚合（图表友好）")
def benchmark_results():
    results_dir = _find_results_dir()
    series: list[dict] = []
    if results_dir is not None:
        for path in sorted(results_dir.glob("*.json")):
            item = _load_one(path)
            if item is not None:
                series.append(item)

    # 按并发升序，保证折线图 x 轴单调
    series.sort(key=lambda s: (s["concurrency"] or 0, s["file"]))

    rps_values = [s["rps"] for s in series if s["rps"] is not None]
    p95_values = [s["p95"] for s in series if s["p95"] is not None]
    summary = {
        "maxRps": max(rps_values) if rps_values else 0,
        "bestP95": min(p95_values) if p95_values else 0,
        "totalRequests": sum(s["requests"] for s in series),
    }
    return {"series": series, "summary": summary}