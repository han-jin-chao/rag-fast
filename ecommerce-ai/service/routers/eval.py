"""评测路由：LLM 评测执行 / 数据集列表 / 历史报告。

  POST /api/eval/run        执行一次评测，返回聚合结果（并发跑用例）
  GET  /api/eval/datasets   列出可用数据集
  GET  /api/eval/runs       列出历史评测报告
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.config import (
    EVAL_DEFAULT_DATASET,
    EVAL_DEFAULT_K,
    EVAL_DEFAULT_MODE,
    EVAL_PASS_THRESHOLD,
    EVAL_USE_JUDGE,
    EVAL_WORKERS,
)
from ..app_state import state

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalRunIn(BaseModel):
    datasetId: str = Field(default=EVAL_DEFAULT_DATASET, description="数据集 id，如 ecom_golden_v1")
    mode: str = Field(default=EVAL_DEFAULT_MODE, pattern="^(fast|deep)$")
    k: int = Field(default=EVAL_DEFAULT_K, ge=1, le=50)
    workers: int | None = Field(default=None, ge=1, le=32)
    useJudge: bool | None = Field(default=None, description="是否启用 LLM-as-judge，缺省读配置")


@router.post("/run")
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