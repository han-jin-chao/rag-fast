"""评测路由：LLM 评测执行 / 数据集列表 / 历史报告。

  POST /api/eval/run                执行一次评测，返回聚合结果（并发跑用例）
  GET  /api/eval/datasets           列出可用数据集
  GET  /api/eval/runs               列出历史评测报告
  GET  /api/eval/runs/{run_id}/metrics  图表友好的指标聚合（可视化看板）
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.config import (
    EVAL_DEFAULT_DATASET,
    EVAL_DEFAULT_K,
    EVAL_DEFAULT_MODE,
    EVAL_PASS_THRESHOLD,
    EVAL_REPORTS_DIR,
    EVAL_USE_JUDGE,
    EVAL_WORKERS,
)
from ..app_state import state
from ..security import require_internal

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalRunIn(BaseModel):
    datasetId: str = Field(default=EVAL_DEFAULT_DATASET, description="数据集 id，如 ecom_golden_v1")
    mode: str = Field(default=EVAL_DEFAULT_MODE, pattern="^(fast|deep)$")
    k: int = Field(default=EVAL_DEFAULT_K, ge=1, le=50)
    workers: int | None = Field(default=None, ge=1, le=32)
    useJudge: bool | None = Field(default=None, description="是否启用 LLM-as-judge，缺省读配置")


@router.post("/run", dependencies=[Depends(require_internal)])
async def run_eval_api(req: EvalRunIn) -> dict:
    """执行评测：加载数据集 → 并发检索/生成/评判 → 聚合 → 落盘报告。"""
    from ecom_kb.eval.dataset import load_dataset
    from ecom_kb.eval.report import write_reports
    from ecom_kb.eval.runner import run_eval

    if state.index is None:
        raise HTTPException(status_code=503, detail="索引未就绪，无法评测")

    try:
        dataset = await asyncio.to_thread(load_dataset, req.datasetId)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"数据集加载失败：{exc}") from exc

    result = await asyncio.to_thread(
        run_eval,
        dataset,
        state.index,
        mode=req.mode,
        k=req.k,
        workers=req.workers or EVAL_WORKERS,
        use_judge=EVAL_USE_JUDGE if req.useJudge is None else req.useJudge,
        pass_threshold=EVAL_PASS_THRESHOLD,
    )
    try:
        result["reports"] = await asyncio.to_thread(write_reports, result)
    except Exception as exc:  # noqa: BLE001 落盘失败不影响返回结果
        result["reports"] = {"error": str(exc)}
    return result


@router.get("/datasets")
async def datasets() -> dict:
    from ecom_kb.eval.dataset import list_datasets

    items = await asyncio.to_thread(list_datasets)
    return {"count": len(items), "datasets": items}


@router.get("/runs")
async def runs() -> dict:
    from ecom_kb.eval.report import list_reports

    items = await asyncio.to_thread(list_reports)
    return {"count": len(items), "runs": items}


# --------------------------------------------------------------------------- #
# 评测可视化：从落盘报告读取 run，聚合为图表友好结构
# --------------------------------------------------------------------------- #
def _reports_dir() -> Path:
    base = Path(EVAL_REPORTS_DIR)
    if not base.is_absolute():
        base = Path(__file__).resolve().parent.parent.parent / base
    return base


def _load_run(run_id: str) -> dict | None:
    """按 runId 读取落盘报告（优先精确文件名，失败再全量扫描）。"""
    base = _reports_dir()
    if not base.exists():
        return None
    candidates = sorted(base.glob(f"*{run_id}*.json"))
    if not candidates:
        candidates = sorted(base.glob("*.json"), reverse=True)
    for fp in candidates:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 坏文件跳过
            continue
        if data.get("runId") == run_id:
            return data
    return None


def _list_runs() -> list[dict]:
    """读取全部落盘报告（按文件名倒序，runId 含时间戳 → 最新在前）。"""
    base = _reports_dir()
    if not base.exists():
        return []
    runs: list[dict] = []
    for fp in sorted(base.glob("*.json"), reverse=True):
        try:
            runs.append(json.loads(fp.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 坏文件跳过
            continue
    return runs


def _created_at(run_id: str | None) -> str:
    """runId 形如 eval-20260101-120000-xxxxxx，解析出创建时间。"""
    parts = (run_id or "").split("-")
    if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
        try:
            return time.strftime(
                "%Y-%m-%d %H:%M:%S",
                time.strptime(f"{parts[1]}-{parts[2]}", "%Y%m%d-%H%M%S"),
            )
        except ValueError:
            return ""
    return ""


def _case_passed(case: dict, pass_metric: str | None, threshold: float) -> bool:
    """单用例是否通过：与 runner 口径一致（judge 正确性或 ROUGE-L 阈值）。"""
    if pass_metric == "correctness":
        value = (case.get("judge") or {}).get("correctness")
    else:
        value = case.get("rougeL_f1")
    return isinstance(value, (int, float)) and value >= threshold


@router.get("/runs/{run_id}/metrics")
async def run_metrics(run_id: str) -> dict:
    """图表友好的指标聚合：概览 / 分组 / 逐用例 / 趋势（最近 10 次 run）。

    数据源为评测落盘报告（data/eval/reports/）；run 不存在返回 404。
    前端看板直接消费：雷达图取 summary.avg + passRate，柱状图取 groups，
    折线图取 trend，表格取 cases。
    """
    run = await asyncio.to_thread(_load_run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="评测记录不存在")

    metrics = run.get("metrics") or {}
    cases = run.get("cases") or []
    pass_metric = run.get("passMetric")
    pass_threshold = run.get("passThreshold") or 0.0

    # 分组：total / passRate / avgRecall（从逐用例聚合，口径与 cases 表一致）
    group_agg: dict[str, dict] = {}
    for c in cases:
        agg = group_agg.setdefault(c.get("group", "default"), {"total": 0, "passed": 0, "recall": []})
        agg["total"] += 1
        if _case_passed(c, pass_metric, pass_threshold):
            agg["passed"] += 1
        recall = c.get("recall@k")
        if isinstance(recall, (int, float)):
            agg["recall"].append(recall)
    groups = [
        {
            "group": name,
            "total": agg["total"],
            "passRate": round(agg["passed"] / agg["total"], 4) if agg["total"] else None,
            "avgRecall": round(sum(agg["recall"]) / len(agg["recall"]), 4) if agg["recall"] else 0.0,
        }
        for name, agg in group_agg.items()
    ]

    # 趋势：最近 10 次 run（倒序取前 10，再升序排列供折线图从左到右）
    recent = await asyncio.to_thread(_list_runs)
    trend = [
        {
            "runId": r.get("runId"),
            "createdAt": _created_at(r.get("runId")),
            "passRate": r.get("passRate"),
            "recallAtK": (r.get("metrics") or {}).get("recall@k"),
            "mrr": (r.get("metrics") or {}).get("mrr"),
        }
        for r in recent[:10]
    ]
    trend.sort(key=lambda t: t.get("runId") or "")

    return {
        "runId": run.get("runId"),
        "createdAt": _created_at(run.get("runId")),
        "summary": {
            "passRate": run.get("passRate"),
            "total": run.get("caseCount", len(cases)),
            "passed": sum(1 for c in cases if _case_passed(c, pass_metric, pass_threshold)),
            "avg": {
                "recallAtK": metrics.get("recall@k"),
                "hitAtK": metrics.get("hit@k"),
                "mrr": metrics.get("mrr"),
                "precisionAtK": metrics.get("precision@k"),
                "rougeL": metrics.get("rougeL_f1"),
                "bleu": metrics.get("bleu"),
            },
        },
        "groups": groups,
        "cases": [
            {
                "id": c.get("id"),
                "group": c.get("group"),
                "recallAtK": c.get("recall@k"),
                "hitAtK": c.get("hit@k"),
                "mrr": c.get("mrr"),
                "precisionAtK": c.get("precision@k"),
                "rougeL": c.get("rougeL_f1"),
                "bleu": c.get("bleu"),
                "passed": _case_passed(c, pass_metric, pass_threshold),
            }
            for c in cases
        ],
        "trend": trend,
    }