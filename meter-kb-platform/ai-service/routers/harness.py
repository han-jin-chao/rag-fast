"""评测 Harness API：暴露已注册的指标/目标/数据集，并支持运行、查询、对比与回归门禁。

底层核心包 meter_kb.harness（registry / runner / gate / report）由独立模块提供，
本路由所有对 meter_kb.harness 的导入均延迟到函数内部并做异常兜底：
  - 列表类端点（/metrics、/targets、/datasets、/runs）在核心缺失时返回空列表；
  - 执行类端点（/run、/runs/{id}、/compare、/gate）在核心缺失时返回 503。
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from security import require_internal

router = APIRouter(prefix="/harness", tags=["评测 Harness"])

_MISSING_DETAIL = "评测 Harness 核心模块（meter_kb.harness）尚未就绪"


class RunRequest(BaseModel):
    """POST /harness/run 请求体（兼容 camelCase 与 snake_case）。"""

    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, description="实验名称，缺省由 target/dataset 生成")
    target: str = Field(min_length=1, description="评测目标名（registry.targets() 注册）")
    dataset: str = Field(min_length=1, description="数据集名（registry.datasets() 注册）")
    metrics: list[str] | None = Field(default=None, description="指标名列表，缺省用目标默认指标")
    concurrency: int = Field(default=4, ge=1, le=64, description="并发度")
    target_kwargs: dict[str, Any] | None = Field(default=None, alias="targetKwargs")
    dataset_kwargs: dict[str, Any] | None = Field(default=None, alias="datasetKwargs")


# --------------------------------------------------------------------------- #
# 通用转换工具
# --------------------------------------------------------------------------- #


def _to_dict(obj: Any) -> dict[str, Any]:
    """把 ExperimentResult / 数据类 / 普通对象统一转成 dict。"""
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "to_dict"):
        try:
            data = obj.to_dict()
            if isinstance(data, dict):
                return dict(data)
        except Exception:
            pass
    if hasattr(obj, "model_dump"):
        try:
            data = obj.model_dump()
            if isinstance(data, dict):
                return dict(data)
        except Exception:
            pass
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        try:
            return dataclasses.asdict(obj)
        except Exception:
            pass
    if hasattr(obj, "__dict__"):
        try:
            return {k: v for k, v in vars(obj).items() if not k.startswith("_")}
        except Exception:
            pass
    return {"value": obj}


def _first_not_none(*values: Any) -> Any:
    for v in values:
        if v is not None:
            return v
    return None


def _extract_id(obj: Any) -> str | None:
    """从结果对象 / 保存返回值中提取实验 ID。"""
    if obj is None:
        return None
    if isinstance(obj, Path):
        return obj.stem or None
    if isinstance(obj, str):
        text = obj.strip()
        if not text:
            return None
        if text.endswith(".json") or "/" in text or "\\" in text:
            return Path(text).stem
        return text
    if isinstance(obj, dict):
        for key in ("experimentId", "experiment_id", "id", "runId", "run_id"):
            v = obj.get(key)
            if v:
                return str(v)
        return None
    for attr in ("experiment_id", "experimentId", "id", "run_id", "runId"):
        v = getattr(obj, attr, None)
        if v:
            return str(v)
    return None


def _metric_value(v: Any) -> Any:
    """从单个指标值中取出数值（兼容 {"value": x} / 数值列表均值）。"""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, dict):
        for key in ("value", "score", "mean", "avg", "result"):
            nv = v.get(key)
            if isinstance(nv, (int, float)) and not isinstance(nv, bool):
                return nv
        return None
    if isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
        return sum(v) / len(v)
    return None


def _extract_metrics(data: dict[str, Any]) -> dict[str, Any]:
    """从结果字典中尽量提取「指标名 -> 数值」映射，兼容 dict / list / 嵌套 summary。"""
    raw = _first_not_none(
        data.get("metrics"),
        data.get("metricValues"),
        data.get("metric_values"),
    )
    if raw is None:
        summary = data.get("summary")
        if isinstance(summary, dict):
            raw = _first_not_none(summary.get("metrics"), summary.get("avg"), summary)
    out: dict[str, Any] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            val = _metric_value(v)
            out[str(k)] = val if val is not None else v
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = _first_not_none(item.get("name"), item.get("metric"), item.get("key"))
                if name:
                    out[str(name)] = _metric_value(item)
            elif isinstance(item, str):
                out[item] = None
    return out


def _metric_names(data: dict[str, Any]) -> list[str]:
    raw = _first_not_none(
        data.get("metrics"),
        data.get("metricValues"),
        data.get("metric_values"),
        data.get("metricNames"),
        data.get("metric_names"),
    )
    names: list[str] = []
    if isinstance(raw, dict):
        names = [str(k) for k in raw.keys()]
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = _first_not_none(item.get("name"), item.get("metric"), item.get("key"))
                if name:
                    names.append(str(name))
            elif isinstance(item, str):
                names.append(item)
    if not names:
        names = list(_extract_metrics(data).keys())
    return names


def _experiment_id(data: dict[str, Any]) -> str | None:
    return _extract_id(data)


def _summary(data: dict[str, Any], fallback_id: str | None = None) -> dict[str, Any]:
    """归一化实验摘要（experimentId/name/target/dataset/metrics/startedAt/durationMs）。"""
    return {
        "experimentId": str(fallback_id or _experiment_id(data) or ""),
        "name": _first_not_none(data.get("name"), data.get("experimentName")),
        "target": _first_not_none(data.get("target"), data.get("targetName"), data.get("target_name")),
        "dataset": _first_not_none(data.get("dataset"), data.get("datasetName"), data.get("dataset_name")),
        "metrics": _metric_names(data),
        "startedAt": _first_not_none(
            data.get("startedAt"),
            data.get("started_at"),
            data.get("createdAt"),
            data.get("created_at"),
        ),
        "durationMs": _first_not_none(
            data.get("durationMs"),
            data.get("duration_ms"),
            data.get("elapsedMs"),
            data.get("elapsed_ms"),
        ),
    }


def _ensure_plugins() -> None:
    """触发 Agent 评测插件（agent_metrics / agent_target）的自动注册。

    核心 registry 只在内置 metrics/targets/datasets 导入时注册；Agent 插件是
    独立模块，需要显式导入一次才会把指标/目标/数据集注册进 registry。
    """
    for mod in ("meter_kb.harness.agent_metrics", "meter_kb.harness.agent_target"):
        try:
            __import__(mod)
        except Exception:
            continue


def _catalog(kind: str) -> list[dict[str, str]]:
    """读取 registry.metrics()/targets()/datasets()，返回 [{name, description}]。"""
    try:
        from meter_kb.harness.registry import registry
    except Exception:
        return []
    _ensure_plugins()
    try:
        items = getattr(registry, kind)()
    except Exception:
        return []
    out: list[dict[str, str]] = []
    if isinstance(items, dict):
        for name, meta in items.items():
            if isinstance(meta, dict):
                desc = meta.get("description") or ""
            else:
                desc = getattr(meta, "description", "") or ""
            out.append({"name": str(name), "description": str(desc)})
    elif isinstance(items, (list, tuple)):
        for meta in items:
            if isinstance(meta, str):
                out.append({"name": meta, "description": ""})
            elif isinstance(meta, dict):
                name = meta.get("name")
                if name:
                    out.append({"name": str(name), "description": str(meta.get("description") or "")})
    return out


def _load_or_404(load_result: Any, experiment_id: str) -> Any:
    """按 ID 加载实验结果；不存在抛 404。"""
    try:
        result = load_result(experiment_id)
    except (FileNotFoundError, KeyError, LookupError, ValueError):
        result = None
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"加载实验失败: {exc}")
    if result is None:
        raise HTTPException(status_code=404, detail=f"实验不存在: {experiment_id}")
    return result


def _save_result(save_result: Any, result: Any, data: dict[str, Any]) -> Any:
    """调用核心 save_result，兼容接收结果对象或结果字典两种签名。"""
    try:
        return save_result(result)
    except TypeError:
        return save_result(data)


# --------------------------------------------------------------------------- #
# 注册目录
# --------------------------------------------------------------------------- #


@router.get("/metrics")
def list_metrics() -> list[dict[str, str]]:
    """已注册指标列表（核心缺失时返回空列表）。"""
    return _catalog("metrics")


@router.get("/targets")
def list_targets() -> list[dict[str, str]]:
    """已注册评测目标列表（核心缺失时返回空列表）。"""
    return _catalog("targets")


@router.get("/datasets")
def list_datasets() -> list[dict[str, str]]:
    """已注册数据集列表（核心缺失时返回空列表）。"""
    return _catalog("datasets")


# --------------------------------------------------------------------------- #
# 运行实验
# --------------------------------------------------------------------------- #


@router.post("/run", dependencies=[Depends(require_internal)])
def run_harness(req: RunRequest) -> dict[str, Any]:
    """运行一次评测实验并保存结果，返回 {experimentId, ...result.to_dict()}。"""
    try:
        from meter_kb.harness.runner import run_experiment, save_result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"{_MISSING_DETAIL}: {exc}")

    _ensure_plugins()
    try:
        result = run_experiment(
            name=req.name or f"{req.target}@{req.dataset}",
            target_name=req.target,
            dataset_name=req.dataset,
            metric_names=req.metrics or None,
            target_kwargs=req.target_kwargs,
            dataset_kwargs=req.dataset_kwargs,
            concurrency=req.concurrency,
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"实验执行失败: {exc}")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"实验执行失败: {exc}")

    data = _to_dict(result)
    try:
        saved = _save_result(save_result, result, data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"实验结果保存失败: {exc}")

    experiment_id = _experiment_id(data) or _extract_id(result) or _extract_id(saved)
    data["experimentId"] = experiment_id or ""
    return data


# --------------------------------------------------------------------------- #
# 历史实验
# --------------------------------------------------------------------------- #


@router.get("/runs")
def list_runs() -> list[dict[str, Any]]:
    """已保存实验列表（摘要，按开始时间倒序；核心缺失时返回空列表）。"""
    try:
        from meter_kb.harness.runner import list_results
    except Exception:
        return []
    try:
        raw_items = list_results()
    except Exception:
        return []

    entries: list[dict[str, Any]] = []
    if isinstance(raw_items, dict):
        iterable = list(raw_items.items())
        for key, item in iterable:
            if isinstance(item, dict):
                entries.append(_summary(item, fallback_id=str(key)))
            else:
                entries.append(_summary(_to_dict(item), fallback_id=str(key)))
    elif isinstance(raw_items, (list, tuple)):
        for item in raw_items:
            if isinstance(item, str):
                entries.append(_summary({}, fallback_id=_extract_id(item)))
            elif isinstance(item, dict):
                entries.append(_summary(item))
            else:
                entries.append(_summary(_to_dict(item)))
    else:
        return []

    # 按 startedAt 倒序，缺失时间排最后
    entries.sort(key=lambda e: str(e.get("startedAt") or ""), reverse=True)
    return entries


@router.get("/runs/{experiment_id}")
def get_run(experiment_id: str) -> dict[str, Any]:
    """完整实验结果（不存在 404）。"""
    try:
        from meter_kb.harness.runner import load_result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"{_MISSING_DETAIL}: {exc}")
    result = _load_or_404(load_result, experiment_id)
    data = _to_dict(result)
    data["experimentId"] = _experiment_id(data) or experiment_id
    return data


# --------------------------------------------------------------------------- #
# 多实验对比
# --------------------------------------------------------------------------- #


@router.get("/compare")
def compare_runs(ids: str = Query(..., description="逗号分隔的 experimentId 列表")) -> dict[str, Any]:
    """多实验结果对比：{experiments:[...], metrics:[{name, values:{id: v}}]}。"""
    id_list = [x.strip() for x in ids.split(",") if x.strip()]
    if not id_list:
        raise HTTPException(status_code=400, detail="ids 不能为空")
    try:
        from meter_kb.harness.runner import load_result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"{_MISSING_DETAIL}: {exc}")

    experiments: list[dict[str, Any]] = []
    metric_values: dict[str, dict[str, Any]] = {}
    metric_order: list[str] = []
    missing: list[str] = []
    for eid in id_list:
        try:
            result = load_result(eid)
        except (FileNotFoundError, KeyError, LookupError, ValueError):
            result = None
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"加载实验失败: {exc}")
        if result is None:
            missing.append(eid)
            continue
        data = _to_dict(result)
        experiments.append(_summary(data, fallback_id=eid))
        values = _extract_metrics(data)
        for name in _metric_names(data):
            if name not in metric_values:
                metric_values[name] = {}
                metric_order.append(name)
        for name, val in values.items():
            if name not in metric_values:
                metric_values[name] = {}
                metric_order.append(name)
            metric_values[name][eid] = val
    if missing:
        raise HTTPException(status_code=404, detail=f"实验不存在: {', '.join(missing)}")

    return {
        "experiments": experiments,
        "metrics": [{"name": name, "values": metric_values[name]} for name in metric_order],
    }


# --------------------------------------------------------------------------- #
# 回归门禁
# --------------------------------------------------------------------------- #


def _parse_rules(raw: str | None) -> Any:
    """解析 query 中的 rules（JSON 字符串）；未提供返回 None。"""
    if raw is None or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="rules 不是合法的 JSON")


@router.get("/gate")
def gate_runs(
    run_id: str = Query(..., description="当前实验 ID"),
    baseline_id: str = Query(..., description="基线实验 ID"),
    rules: str | None = Query(
        default=None,
        description='可选：规则 JSON，如 {"min":{"recallAtK":0.9},"max_drop":{"mrr":0.05}}',
    ),
    min_threshold: float | None = Query(
        default=None,
        alias="min",
        description="未提供 rules 时，对当前实验全部指标应用的默认 min 阈值（缺省 0.0）",
    ),
) -> dict[str, Any]:
    """回归门禁：比较当前实验与基线实验，返回 evaluate_regression 结果。"""
    try:
        from meter_kb.harness.gate import evaluate_regression
        from meter_kb.harness.runner import load_result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"{_MISSING_DETAIL}: {exc}")

    parsed_rules = _parse_rules(rules)
    current = _load_or_404(load_result, run_id)
    baseline = _load_or_404(load_result, baseline_id)
    if parsed_rules is None:
        # 未显式提供规则：对当前实验全部指标套用默认 min 阈值
        threshold = min_threshold if min_threshold is not None else 0.0
        metric_names = list(_extract_metrics(_to_dict(current)).keys())
        parsed_rules = {"min": {name: threshold for name in metric_names}}
    try:
        outcome = evaluate_regression(current, baseline, parsed_rules)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"门禁评估失败: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"门禁评估失败: {exc}")

    if isinstance(outcome, bool):
        payload: dict[str, Any] = {"passed": outcome}
    else:
        payload = _to_dict(outcome)
    return {
        "runId": run_id,
        "baselineId": baseline_id,
        "rules": parsed_rules,
        **payload,
    }
