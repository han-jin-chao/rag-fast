"""RAGAS 评测路由：数据集管理 / 评测执行 / 历史查询 / 报告导出 / 质量门禁。

引擎在 meter_kb/ragas_eval/runner.py；本层只做参数转换与 HTTP 包装。
评测执行（检索 + 生成 + LLM-as-judge）为同步阻塞操作，FastAPI 会在线程池跑。
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app_state import state
from identity import current_principal
from meter_kb import config as cfg
from meter_kb.ragas_eval import optimizer as opt
from meter_kb.ragas_eval import runner
from meter_kb.ragas_eval.dataset import (
    cases_from_dataset,
    dataset_from_cases,
    list_datasets as _list_datasets,
    load_dataset_by_id,
    save_dataset as _save_dataset,
    slugify,
)

router = APIRouter(prefix="/eval/ragas", tags=["RAGAS 评测"])


class RagasCaseIn(BaseModel):
    id: str | None = None
    group: str = "通用"
    question: str
    expectedAnswer: str = ""
    expectedDocs: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    difficulty: str = "normal"
    notes: str = ""


class RagasRunIn(BaseModel):
    cases: list[RagasCaseIn] = Field(default_factory=list)
    mode: str = "deep"
    k: int = 5
    datasetId: str | None = None
    datasetName: str = "临时评测"
    datasetVersion: str = "1.0"
    description: str = ""
    persist: bool | None = None
    # 是否启用 RAGAS LLM 指标；None 取配置。外部 LLM 额度不足时可传 false 跑纯离线评测。
    ragas: bool | None = None


class DatasetIn(BaseModel):
    name: str
    version: str = "1.0"
    description: str = ""
    datasetId: str | None = None
    cases: list[RagasCaseIn]


def _payload_cases(payload) -> list[dict]:
    """把请求用例转成引擎契约（snake_case + camelCase 兼容）。"""
    return [
        {
            "id": c.id or f"case{i + 1}",
            "group": c.group,
            "question": c.question,
            "expected_answer": c.expectedAnswer,
            "expected_docs": c.expectedDocs,
        }
        for i, c in enumerate(payload.cases)
    ]


@router.get("/status")
def status() -> dict:
    """评测能力自检：ragas 可用性 / 版本 / 指标 / 并发。"""
    return runner.get_status()


@router.get("/datasets")
def datasets() -> list[dict]:
    """列出已保存的评测数据集（按更新时间倒序）。"""
    return _list_datasets()


@router.get("/datasets/{dataset_id}")
def dataset_detail(dataset_id: str, version: str | None = Query(None)) -> dict:
    """读取单个数据集详情（含用例）。"""
    ds = load_dataset_by_id(dataset_id, version)
    if ds is None:
        raise HTTPException(404, "数据集不存在")
    return {
        "id": ds.id,
        "name": ds.name,
        "version": ds.version,
        "description": ds.description,
        "createdAt": ds.created_at,
        "updatedAt": ds.updated_at,
        "caseCount": len(ds.cases),
        "cases": cases_from_dataset(ds),
    }


@router.post("/datasets")
def create_dataset(payload: DatasetIn) -> dict:
    """新建/覆盖保存评测数据集，返回元信息。"""
    if not payload.cases:
        raise HTTPException(400, "数据集用例为空")
    ds = dataset_from_cases(
        _payload_cases(payload),
        name=payload.name,
        dataset_id=payload.datasetId,
        version=payload.version,
    )
    ds.description = payload.description
    path = _save_dataset(ds)
    return {
        "id": ds.id,
        "name": ds.name,
        "version": ds.version,
        "caseCount": len(ds.cases),
        "path": path,
    }


@router.post("/run")
def run(payload: RagasRunIn) -> dict:
    """执行一次 RAGAS 评测（检索 + 生成 + ragas 指标 + 离线指标 + 门禁）。"""
    if state.index is None:
        raise HTTPException(503, "知识库索引未就绪")

    ds = None
    if payload.datasetId:
        ds = load_dataset_by_id(payload.datasetId, payload.datasetVersion)
        if ds is None:
            raise HTTPException(404, "数据集不存在")

    cases = _payload_cases(payload)
    if not cases and ds is not None:
        cases = cases_from_dataset(ds)
    if not cases:
        raise HTTPException(400, "评测用例为空")

    if ds is None:
        ds = dataset_from_cases(
            cases, name=payload.datasetName, version=payload.datasetVersion
        )
        ds.description = payload.description

    return runner.run_ragas_evaluation(
        state.index,
        cases,
        mode=payload.mode,
        k=payload.k,
        dataset=ds,
        persist=payload.persist,
        ragas=payload.ragas,
    )


@router.get("/runs")
def runs(dataset_id: str | None = Query(None), limit: int = Query(50, ge=1, le=200)) -> list[dict]:
    """评测历史列表（可按数据集过滤）。"""
    return runner.list_runs(dataset_id, limit)


@router.get("/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    """单条评测详情（含逐用例分数）。"""
    run = runner.get_run(run_id)
    if run is None:
        raise HTTPException(404, "评测记录不存在")
    return run


@router.get("/runs/{run_id}/report")
def run_report(run_id: str, format: str = Query("html", pattern="^(html|markdown|json)$")) -> Response:
    """导出评测报告（HTML / Markdown / JSON）。"""
    try:
        content, media = runner.render_report(run_id, format)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return Response(content=content, media_type=media)


def _score(case: dict, key: str):
    """从用例 scores 中安全取指标值（缺失返回 None）。"""
    return (case.get("scores") or {}).get(key)


@router.get("/runs/{run_id}/metrics")
def run_metrics(run_id: str) -> dict:
    """图表友好的指标聚合：概览 / 分组 / 逐用例 / 趋势（该数据集最近 10 次 run）。

    供前端可视化看板直接消费：雷达图取 summary.avg + passRate，柱状图取 groups，
    折线图取 trend，表格取 cases。
    """
    run = runner.get_run(run_id)
    if run is None:
        raise HTTPException(404, "评测记录不存在")

    summary = run.get("summary") or {}
    avg = summary.get("avg") or {}

    groups = [
        {
            "group": name,
            "total": (g or {}).get("total"),
            "passRate": (g or {}).get("passRate"),
            "avgRecall": (g or {}).get("avgRecall"),
        }
        for name, g in (summary.get("byGroup") or {}).items()
    ]

    cases = [
        {
            "id": c.get("id"),
            "group": c.get("group"),
            "recallAtK": _score(c, "recallAtK"),
            "mrr": _score(c, "mrr"),
            "precisionAtK": _score(c, "precisionAtK"),
            "rougeL": _score(c, "rougeL"),
            "ndcgAtK": _score(c, "ndcgAtK"),
            "bleu": _score(c, "bleu"),
            "citationAccuracy": _score(c, "citationAccuracy"),
            "hallucinationRate": _score(c, "hallucinationRate"),
            "passed": bool(c.get("passed")),
        }
        for c in (run.get("cases") or [])
    ]

    # 趋势：该数据集最近 10 次 run，按创建时间升序（折线图从左到右）
    dataset_id = (run.get("dataset") or {}).get("id")
    rows = runner.list_runs(dataset_id, 10)
    trend = []
    for r in sorted(rows, key=lambda x: x.get("created_at") or ""):
        metrics = json.loads(r.get("metrics_json") or "{}")
        r_avg = metrics.get("avg") or {}
        trend.append(
            {
                "runId": r.get("id"),
                "createdAt": r.get("created_at"),
                "passRate": r.get("pass_rate"),
                "recallAtK": r_avg.get("recallAtK"),
                "mrr": r_avg.get("mrr"),
            }
        )

    return {
        "runId": run.get("runId"),
        "createdAt": run.get("createdAt"),
        "summary": {
            "passRate": summary.get("passRate"),
            "total": summary.get("total"),
            "passed": summary.get("passed"),
            "avg": avg,
        },
        "groups": groups,
        "cases": cases,
        "trend": trend,
    }


def _to_trend_run(row: dict) -> dict:
    """把 list_runs 的扁平行映射成 report.render_trend 期望的 camelCase 嵌套结构。

    list_runs 返回 runs 表的原始行（dataset_name / pass_rate / created_at / metrics_json），
    而渲染契约读取 dataset.name / summary.passRate / summary.avg / createdAt；
    metrics_json 里存的就是 summary 整体，取出 avg 即可。
    """
    try:
        metrics = json.loads(row.get("metrics_json") or "{}")
    except (TypeError, ValueError):
        metrics = {}
    if not isinstance(metrics, dict):
        metrics = {}
    return {
        "runId": row.get("id"),
        "createdAt": row.get("created_at"),
        "mode": row.get("mode"),
        "dataset": {
            "id": row.get("dataset_id"),
            "name": row.get("dataset_name"),
            "version": row.get("dataset_version"),
        },
        "summary": {
            "passRate": row.get("pass_rate"),
            "avg": metrics.get("avg") or {},
        },
    }


@router.get("/trend")
def trend(
    dataset_id: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
) -> dict:
    """指标趋势：返回 Markdown 趋势表 + 原始 run 列表。"""
    from meter_kb.ragas_eval import report as _report

    rows = runner.list_runs(dataset_id, limit)
    # render_trend 按时间正序渲染并读取嵌套字段，这里先升序再映射成嵌套结构；
    # 响应中的 runs 仍保留原始行，避免改变对外契约。
    trend_rows = sorted(
        (_to_trend_run(r) for r in rows), key=lambda r: r.get("createdAt") or ""
    )
    return {"markdown": _report.render_trend(trend_rows), "runs": rows}


@router.get("/compare")
def compare(run_ids: str = Query(..., description="逗号分隔的 runId 列表")) -> dict:
    """多版本评测对比（逐指标差值）。"""
    ids = [x.strip() for x in run_ids.split(",") if x.strip()]
    if len(ids) < 2:
        raise HTTPException(400, "至少需要两个 runId")
    return runner.compare_runs(ids)


@router.get("/gate")
def gate() -> dict:
    """查看当前质量门禁规则。"""
    from meter_kb.ragas_eval.gate import resolve_rules

    return {"rules": resolve_rules(), "source": "config.RAGAS['gate']"}


# ---------------------------------------------------------------------------- #
# 可视化仪表盘 + 评测驱动优化
# ---------------------------------------------------------------------------- #
def _require_admin(p) -> None:
    if (getattr(p, "role", "") or "").upper() != "ADMIN":
        raise HTTPException(403, "仅管理员可执行该操作")


class OptimizeApplyIn(BaseModel):
    run_id: str | None = None
    rule_ids: list[str] | None = None


class AutoOptimizeIn(BaseModel):
    enabled: bool = True
    mode: str = "suggest"


@router.get("/dashboard")
def dashboard(limit: int = Query(50, ge=1, le=200)) -> dict:
    """仪表盘聚合：趋势折线 / 指标雷达 / 分组统计 / 门禁与自动优化开关。"""
    rows = runner.list_runs(None, limit)
    return opt.build_dashboard(rows)


@router.get("/optimize/rules")
def optimize_rules() -> dict:
    """优化规则清单（含触发条件与动作，供前端渲染优化面板）。"""
    return {
        "rules": opt.rules_status(),
        "autoOptimize": cfg.RAGAS.get("auto_optimize"),
        "autoOptimizeMode": cfg.RAGAS.get("auto_optimize_mode"),
    }


def _latest_run() -> dict | None:
    """取最近一次评测（不限数据集）。"""
    rows = runner.list_runs(None, 1)
    return runner.get_run(rows[0]["id"]) if rows else None


@router.post("/optimize/suggest")
def optimize_suggest(run_id: str | None = Query(None)) -> dict:
    """基于某次评测生成优化建议（只读，不落盘）。"""
    run = runner.get_run(run_id) if run_id else _latest_run()
    if run is None:
        raise HTTPException(404, "没有可用的评测记录，请先跑一次评测")
    return {"runId": run.get("runId"), "suggestions": opt.suggest(run)}


@router.post("/optimize/apply")
def optimize_apply(body: OptimizeApplyIn, p=Depends(current_principal)) -> dict:
    """手动触发优化：应用指定规则（不传则全部）到运行时配置中心。"""
    _require_admin(p)
    run = runner.get_run(body.run_id) if body.run_id else _latest_run()
    if run is None:
        raise HTTPException(404, "没有可用的评测记录，请先跑一次评测")
    suggestions = opt.suggest(run)
    result = opt.apply_suggestions(suggestions, body.rule_ids)
    return {"runId": run.get("runId"), **result}


@router.post("/optimize/auto")
def optimize_auto(body: AutoOptimizeIn, p=Depends(current_principal)) -> dict:
    """切换「规则自动优化」开关与模式（suggest=只建议 / apply=自动落盘）。"""
    _require_admin(p)
    cfg.RAGAS["auto_optimize"] = bool(body.enabled)
    cfg.RAGAS["auto_optimize_mode"] = "apply" if body.mode == "apply" else "suggest"
    # 同步落盘到运行时覆盖文件，保证重启后仍生效
    cfg.save_runtime_config({"ragas": {"auto_optimize": cfg.RAGAS["auto_optimize"],
                                       "auto_optimize_mode": cfg.RAGAS["auto_optimize_mode"]}})
    return {"autoOptimize": cfg.RAGAS["auto_optimize"], "mode": cfg.RAGAS["auto_optimize_mode"]}
