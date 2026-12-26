"""评测实验执行器：并发跑样本 → 计算指标 → 聚合 avg / by_group → 持久化。

入口：
  run_experiment(name, target_name, dataset_name, metric_names=None,
                 target_kwargs=None, dataset_kwargs=None, concurrency=4, config=None)
  save_result(result, dir=None) / list_results(dir=None) / load_result(experiment_id)

结果默认落盘到 <仓库根>/data/harness/runs/{experiment_id}.json。
"""

from __future__ import annotations

import json
import math
import os
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import datasets as _datasets  # 触发内置数据集注册
from . import metrics as _metrics  # noqa: F401 触发内置指标注册
from .registry import registry
from .types import ExperimentResult, HarnessSample, SampleResult, TargetOutput

# 仓库根：meter_kb/harness/runner.py -> parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNS_DIRNAME = "data/harness/runs"


# --------------------------------------------------------------------------- #
# 路径与工具
# --------------------------------------------------------------------------- #
def runs_dir(dir: str | Path | None = None) -> Path:
    """结果目录：显式 dir > 环境变量 HARNESS_RUNS_DIR > 仓库根 data/harness/runs。"""
    if dir:
        return Path(dir)
    env = os.environ.get("HARNESS_RUNS_DIR")
    if env:
        return Path(env)
    return _REPO_ROOT / DEFAULT_RUNS_DIRNAME


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _avg(values: list[float | None]) -> float | None:
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return None
    return round(sum(vals) / len(vals), 4)


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 4)


def _as_output(raw: Any, started: float) -> TargetOutput:
    """把目标返回值规整为 TargetOutput（兼容返回 dict 的自定义目标）。"""
    if isinstance(raw, TargetOutput):
        return raw
    if isinstance(raw, dict):
        out = TargetOutput.from_dict(raw)
        if not out.latency_ms:
            out.latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return out
    return TargetOutput(error=f"目标返回了非法类型：{type(raw).__name__}")


# --------------------------------------------------------------------------- #
# 单样本执行
# --------------------------------------------------------------------------- #
def _score_sample(
    sample: HarnessSample,
    output: TargetOutput,
    metric_fns: list[tuple[str, Callable[[HarnessSample, TargetOutput], float | None]]],
) -> dict[str, float | None]:
    scores: dict[str, float | None] = {}
    for name, fn in metric_fns:
        try:
            scores[name] = _coerce_float(fn(sample, output))
        except Exception:  # noqa: BLE001 单个指标异常不影响其余指标
            scores[name] = None
    return scores


def _run_one(
    target: Any,
    sample: HarnessSample,
    metric_fns: list[tuple[str, Callable[[HarnessSample, TargetOutput], float | None]]],
) -> SampleResult:
    started = time.perf_counter()
    try:
        raw = target.run(sample)
        output = _as_output(raw, started)
    except Exception as exc:  # noqa: BLE001 单条目标异常不拖垮整批
        output = TargetOutput(
            error=f"{type(exc).__name__}: {exc}",
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )
    metrics = _score_sample(sample, output, metric_fns)
    return SampleResult(
        sample_id=sample.id,
        question=sample.question,
        group=sample.group or "通用",
        output=output,
        metrics=metrics,
    )


# --------------------------------------------------------------------------- #
# 聚合
# --------------------------------------------------------------------------- #
def _aggregate(
    samples: list[SampleResult], metric_names: list[str]
) -> tuple[dict[str, float | None], dict[str, Any]]:
    metrics = {m: _avg([s.metrics.get(m) for s in samples]) for m in metric_names}

    groups: list[str] = []
    for s in samples:
        g = s.group or "通用"
        if g not in groups:
            groups.append(g)
    by_group: dict[str, Any] = {}
    for g in groups:
        sub = [s for s in samples if (s.group or "通用") == g]
        by_group[g] = {
            "count": len(sub),
            "metrics": {
                m: _avg([s.metrics.get(m) for s in sub]) for m in metric_names
            },
        }
    return metrics, by_group


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def run_experiment(
    name: str,
    target_name: str,
    dataset_name: str,
    metric_names: list[str] | None = None,
    target_kwargs: dict[str, Any] | None = None,
    dataset_kwargs: dict[str, Any] | None = None,
    concurrency: int = 4,
    config: dict[str, Any] | None = None,
) -> ExperimentResult:
    """并发执行一次评测实验，返回聚合后的 ExperimentResult（不自动落盘）。"""
    started_at = _now_iso()
    t0 = time.perf_counter()

    target_kwargs = dict(target_kwargs or {})
    dataset_kwargs = dict(dataset_kwargs or {})

    samples = registry.load_dataset(dataset_name, **dataset_kwargs)
    target = registry.build_target(target_name, **target_kwargs)

    if metric_names is None:
        metric_names = list(registry.metrics().keys())
    metric_names = [str(m).strip() for m in metric_names if str(m).strip()]
    metric_fns = [(m, registry.metric(m)) for m in metric_names]

    workers = max(1, int(concurrency or 1))
    results: list[SampleResult | None] = [None] * len(samples)
    if samples:
        with ThreadPoolExecutor(max_workers=min(workers, len(samples))) as pool:
            futures = {
                pool.submit(_run_one, target, sample, metric_fns): i
                for i, sample in enumerate(samples)
            }
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    results[i] = fut.result()
                except Exception as exc:  # noqa: BLE001 双保险
                    s = samples[i]
                    results[i] = SampleResult(
                        sample_id=s.id,
                        question=s.question,
                        group=s.group or "通用",
                        output=TargetOutput(error=f"{type(exc).__name__}: {exc}"),
                        metrics={m: None for m in metric_names},
                    )
    ordered = [r for r in results if r is not None]

    metrics, by_group = _aggregate(ordered, metric_names)

    dataset_version = ""
    try:
        dataset_version = _datasets.get_dataset_version(dataset_name)
    except Exception:  # noqa: BLE001 版本号仅用于展示
        dataset_version = ""

    run_config: dict[str, Any] = {
        "target": target_name,
        "dataset": dataset_name,
        "metric_names": metric_names,
        "target_kwargs": target_kwargs,
        "dataset_kwargs": dataset_kwargs,
        "concurrency": workers,
    }
    # 数据集与语料漂移审计：expected_docs 指向不存在的文件时，Recall/nDCG 会永远算不满
    try:
        from .datasets import audit_expected_docs

        audit = audit_expected_docs(samples)
        run_config["datasetAudit"] = audit
        if audit["missing"]:
            missing = audit["missing"]
            print(
                f"  [数据集审计] {len(missing)}/{audit['checked']} 条样本的 expectedDocs "
                f"在 {audit['docs_dir']} 里找不到，检索类指标会被低估："
                + "；".join(f"{sid}→{','.join(names)}" for sid, names in list(missing.items())[:5]),
                flush=True,
            )
    except Exception:  # noqa: BLE001 审计失败不影响评测
        pass
    if config:
        run_config.update(config)

    return ExperimentResult(
        experiment_id=uuid.uuid4().hex[:12],
        name=name,
        target=target_name,
        dataset=dataset_name,
        dataset_version=dataset_version,
        metrics=metrics,
        by_group=by_group,
        samples=ordered,
        config=run_config,
        started_at=started_at,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        passed=None,
    )


# --------------------------------------------------------------------------- #
# 持久化
# --------------------------------------------------------------------------- #
def _json_safe(value: Any) -> Any:
    """把不可 JSON 序列化的值降级为类型名（如索引对象 → "VectorStoreIndex"）。

    评测目标会把 index / LLM 等运行时对象塞进 config.target_kwargs，落盘时
    必须降级成类型名，否则 save_result 会因 TypeError 直接失败。
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return type(value).__name__


def save_result(result: ExperimentResult | dict[str, Any], dir: str | Path | None = None) -> Path:
    """把实验结果写入 JSON，返回文件路径（默认 data/harness/runs/{experiment_id}.json）。"""
    data = result.to_dict() if isinstance(result, ExperimentResult) else dict(result)
    exp_id = str(data.get("experiment_id") or "").strip()
    if not exp_id:
        exp_id = uuid.uuid4().hex[:12]
        data["experiment_id"] = exp_id
    out_dir = runs_dir(dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{exp_id}.json"
    path.write_text(
        json.dumps(_json_safe(data), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def _result_path(experiment_id: str, dir: str | Path | None = None) -> Path:
    """解析结果文件路径：支持传 experiment_id 或直接传 .json 路径。"""
    raw = str(experiment_id)
    p = Path(raw)
    if p.suffix.lower() == ".json" and p.exists():
        return p
    if p.exists() and p.is_file():
        return p
    base = runs_dir(dir)
    return base / (raw if raw.endswith(".json") else f"{raw}.json")


def load_result(
    experiment_id: str, dir: str | Path | None = None
) -> ExperimentResult:
    """按 experiment_id 读取实验结果（也接受结果 JSON 文件路径）。"""
    path = _result_path(experiment_id, dir)
    if not path.exists():
        raise FileNotFoundError(f"未找到实验结果：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return ExperimentResult.from_dict(data)


def list_results(dir: str | Path | None = None) -> list[dict[str, Any]]:
    """列出结果目录下的实验摘要，按开始时间倒序。"""
    base = runs_dir(dir)
    if not base.exists():
        return []
    items: list[dict[str, Any]] = []
    for f in sorted(base.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        items.append(
            {
                "experiment_id": str(data.get("experiment_id") or f.stem),
                "name": str(data.get("name") or ""),
                "target": str(data.get("target") or ""),
                "dataset": str(data.get("dataset") or ""),
                "dataset_version": str(data.get("dataset_version") or ""),
                "metrics": data.get("metrics") or {},
                "started_at": str(data.get("started_at") or ""),
                "duration_ms": int(data.get("duration_ms") or 0),
                "sample_count": len(data.get("samples") or []),
                "passed": data.get("passed"),
                "path": str(f),
            }
        )
    items.sort(key=lambda x: (x["started_at"], x["experiment_id"]), reverse=True)
    return items
