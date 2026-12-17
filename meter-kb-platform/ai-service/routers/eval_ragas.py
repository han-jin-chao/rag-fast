"""RAGAS 评测路由：数据集管理 / 评测执行 / 历史查询 / 报告导出 / 质量门禁。

引擎在 meter_kb/ragas_eval/runner.py；本层只做参数转换与 HTTP 包装。
评测执行（检索 + 生成 + LLM-as-judge）为同步阻塞操作，FastAPI 会在线程池跑。
"""

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app_state import state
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


@router.get("/trend")
def trend(
    dataset_id: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
) -> dict:
    """指标趋势：返回 Markdown 趋势表 + 原始 run 列表。"""
    from meter_kb.ragas_eval import report as _report

    rows = runner.list_runs(dataset_id, limit)
    rows = sorted(rows, key=lambda r: r.get("createdAt") or "")
    return {"markdown": _report.render_trend(rows), "runs": rows}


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
