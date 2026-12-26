"""评测执行器：并发跑样本 → 计算指标 → 聚合（整体 / 分组）→ 汇总耗时。"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .datasets import load_dataset
from .registry import get_metric, list_metrics
from .targets import Target, get_target
from .types import EvalCase, EvalResult

MetricFn = Callable[..., Any]


def _coerce(value: Any) -> float | None:
    """指标值规整为 float；None / NaN / Inf / 非法值返回 None。"""
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return round(result, 4)


def _gold_of(case: EvalCase) -> dict[str, Any]:
    return {
        "expected_docs": list(case.expected_docs),
        "expected_answer": case.expected_answer,
    }


def _run_one(
    target: Target,
    case: EvalCase,
    ctx: dict[str, Any],
    metric_fns: list[tuple[str, MetricFn]],
) -> EvalResult:
    """跑单条样本：目标产出 pred → 逐指标打分；异常不拖垮整批。"""
    started = time.perf_counter()
    try:
        result = target.run_case(case, ctx)
        if not isinstance(result, EvalResult):
            result = EvalResult(
                case_id=case.id,
                group=case.group,
                question=case.question,
                error=f"目标返回非法类型：{type(result).__name__}",
            )
        if not result.latency_ms:
            result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
    except Exception as exc:  # noqa: BLE001 单条目标异常只影响该条
        result = EvalResult(
            case_id=case.id,
            group=case.group,
            question=case.question,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            error=f"{type(exc).__name__}: {exc}",
        )

    if result.error is not None:
        result.metrics = {name: None for name, _ in metric_fns}
        return result

    gold = _gold_of(case)
    scores: dict[str, float | None] = {}
    for name, fn in metric_fns:
        try:
            scores[name] = _coerce(fn(result.pred, gold))
        except Exception:  # noqa: BLE001 单个指标异常不影响其余指标
            scores[name] = None
    result.metrics = scores
    return result


def _avg(values: list[float | None]) -> float | None:
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return None
    return round(sum(vals) / len(vals), 4)


def run(
    dataset_path: str | Path,
    target: str | Target,
    metrics: list[str] | None = None,
    concurrency: int = 1,
    ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行一次评测，返回可序列化的聚合结果。

    :param dataset_path: 数据集文件（.json / .jsonl）
    :param target: 目标名（retrieval / rag / agent）或 Target 实例
    :param metrics: 指标名列表；为空时用全部已注册指标
    :param concurrency: 并发线程数
    :param ctx: 目标上下文（retriever / generator / k 等）
    """
    cases = load_dataset(dataset_path)
    tgt = get_target(target) if isinstance(target, str) else target

    names = [str(m).strip() for m in (metrics or []) if str(m).strip()]
    if not names:
        names = [item["name"] for item in list_metrics()]
    metric_fns: list[tuple[str, MetricFn]] = [(name, get_metric(name)) for name in names]

    workers = max(1, int(concurrency or 1))
    started = time.perf_counter()
    results: list[EvalResult] = []
    if cases:
        with ThreadPoolExecutor(max_workers=min(workers, len(cases))) as pool:
            futures = {
                pool.submit(_run_one, tgt, case, ctx or {}, metric_fns): i
                for i, case in enumerate(cases)
            }
            ordered: list[EvalResult | None] = [None] * len(cases)
            for future in as_completed(futures):
                ordered[futures[future]] = future.result()
            results = [item for item in ordered if item is not None]

    aggregated = {name: _avg([r.metrics.get(name) for r in results]) for name in names}

    groups: list[str] = []
    for result in results:
        group = result.group or "default"
        if group not in groups:
            groups.append(group)
    by_group: dict[str, Any] = {}
    for group in groups:
        subset = [r for r in results if (r.group or "default") == group]
        by_group[group] = {
            "count": len(subset),
            "metrics": {name: _avg([r.metrics.get(name) for r in subset]) for name in names},
        }

    return {
        "dataset": str(dataset_path),
        "target": tgt.name,
        "case_count": len(cases),
        "error_count": sum(1 for r in results if r.error),
        "metrics": aggregated,
        "by_group": by_group,
        "results": [result.to_dict() for result in results],
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "concurrency": workers,
    }
