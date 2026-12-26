"""评测 Harness 路由（项目B）：指标 / 目标 / 运行 / 门禁。

  GET  /harness/metrics   已注册指标清单
  GET  /harness/targets   已注册评测目标
  POST /harness/run       执行一次评测（写接口，需内部令牌）
  POST /harness/gate      按规则评估指标是否回归通过
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.harness import evaluate_regression, list_metrics, list_targets
from ecom_kb.harness import run as run_eval

from ..security import require_internal

router = APIRouter(prefix="/harness", tags=["harness"])


class RunIn(BaseModel):
    dataset: str = Field(description="数据集文件路径（.json / .jsonl）")
    target: str = Field(default="retrieval", description="retrieval / rag / agent")
    metrics: list[str] = Field(default_factory=list, description="指标名；空表示全部")
    concurrency: int = Field(default=1, ge=1, le=32)


class GateIn(BaseModel):
    metrics: dict[str, float | None] = Field(description="当前指标：指标名 → 数值")
    rules: list[dict] = Field(description="门禁规则数组")
    baseline: dict[str, float | None] | None = Field(default=None, description="基线指标")


@router.get("/metrics")
def metrics_list() -> dict:
    items = list_metrics()
    return {"count": len(items), "metrics": items}


@router.get("/targets")
def targets_list() -> dict:
    items = list_targets()
    return {"count": len(items), "targets": items}


@router.post("/run", dependencies=[Depends(require_internal)])
async def run_api(req: RunIn) -> dict:
    """执行一次评测；数据集缺失返回 404，目标 / 指标未注册返回 400。"""
    try:
        return await asyncio.to_thread(
            run_eval,
            req.dataset,
            req.target,
            req.metrics or None,
            req.concurrency,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 统一转 500 并保留原因
        raise HTTPException(status_code=500, detail=f"评测执行失败：{exc}") from exc


@router.post("/gate")
def gate_api(req: GateIn) -> dict:
    """按规则评估指标：支持 min / max / max_drop 三类。"""
    return evaluate_regression(req.metrics, req.rules, req.baseline)
