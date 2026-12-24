"""压测结果可视化路由：读取 benchmark/results/*.json 聚合成图表数据。

- GET /api/benchmark/results
    series   : 逐条压测结果（file/concurrency/requests/success/failed/rps/avgMs/p50/p95/p99）
    summary  : { maxRps, bestP95, totalRequests }
    scaling  : 客户端进程数扩展实验 [{processes, rps}]

结果目录多候选（容器 / 本机仓库根），找不到时返回空数组，不抛异常。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["benchmark"])


def _candidate_dirs() -> list[Path]:
    """benchmark 目录候选：容器挂载 / 项目根 / 仓库根 / 当前工作目录。

    本项目数据位于 ecommerce-ai/benchmark（文件相对路径 parents[2]）；
    仓库根（git root，rag-fast）下的 benchmark 属于其它子项目，仅作兜底候选。
    """
    here = Path(__file__).resolve()
    candidates = [Path("/app/benchmark")]
    for depth in (2, 3):
        if len(here.parents) > depth:
            candidates.append(here.parents[depth] / "benchmark")
    candidates.append(Path.cwd() / "benchmark")
    candidates.append(Path.cwd() / "ecommerce-ai" / "benchmark")
    return candidates


def _results_dir() -> Path | None:
    for candidate in _candidate_dirs():
        if (candidate / "results").is_dir():
            return candidate / "results"
    return None


def _round(value: object, ndigits: int = 2) -> float:
    try:
        return round(float(value), ndigits)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _load(results_dir: Path) -> tuple[list[dict], list[dict]]:
    """解析目录下所有 JSON：单条结果 → series，进程扩展实验 → scaling。"""
    series: list[dict] = []
    scaling: list[dict] = []
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue

        # 客户端进程数扩展实验（scaling_experiment.json）
        cases = data.get("cases")
        if isinstance(cases, list):
            for case in cases:
                if not isinstance(case, dict):
                    continue
                processes = case.get("client_processes")
                rps = case.get("aggregate_rps")
                if processes is None or rps is None:
                    continue
                scaling.append(
                    {"processes": int(processes), "rps": _round(rps, 2)}
                )
            continue

        # 汇总文件（summary.json 含 results 列表）跳过，避免与单文件重复
        if "results" in data and "latency_ms" not in data:
            continue

        latency = data.get("latency_ms")
        concurrency = data.get("concurrency")
        if concurrency is None or not isinstance(latency, dict):
            continue

        failed = data.get("failure", data.get("failed", 0))
        series.append(
            {
                "file": path.name,
                "concurrency": int(concurrency),
                "requests": int(data.get("requests", 0) or 0),
                "success": int(data.get("success", 0) or 0),
                "failed": int(failed or 0),
                "rps": _round(data.get("rps", 0), 2),
                "avgMs": _round(latency.get("mean", 0), 3),
                "p50": _round(latency.get("p50", 0), 3),
                "p95": _round(latency.get("p95", 0), 3),
                "p99": _round(latency.get("p99", 0), 3),
            }
        )
    return series, scaling


def _summarize(series: list[dict]) -> dict:
    if not series:
        return {"maxRps": 0.0, "bestP95": 0.0, "totalRequests": 0}
    return {
        "maxRps": max(item["rps"] for item in series),
        "bestP95": min(item["p95"] for item in series),
        "totalRequests": sum(item["requests"] for item in series),
    }


@router.get("/benchmark/results")
def benchmark_results() -> dict:
    results_dir = _results_dir()
    if results_dir is None:
        return {"series": [], "summary": _summarize([]), "scaling": []}
    series, scaling = _load(results_dir)
    series.sort(key=lambda s: (s["concurrency"], s["file"]))
    scaling.sort(key=lambda s: s["processes"])
    return {"series": series, "summary": _summarize(series), "scaling": scaling}