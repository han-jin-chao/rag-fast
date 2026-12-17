"""RAGAS 评测引擎：企业级 RAG 质量评测的统一入口。

两阶段设计（面试可讲）：
  阶段一（自研并发）：线程池并发执行「混合检索 + rerank + 固定提示词生成」，
    产出每条用例的 retrieved_contexts 与 response，保证 RAG 执行侧高吞吐；
  阶段二（ragas 官方）：用 ragas `aevaluate` + `RunConfig` 并发计算 LLM-as-judge
    指标（忠实度 / 答案相关性 / 上下文精确率 / 上下文召回率 / 答案正确性），
    超时与重试由 ragas RunConfig 统一托管。

另融合现有离线指标（BLEU / ROUGE-L / 引用一致度 / 幻觉率 / 检索 Recall@k 等），
在 ragas 不可用或执行异常时自动降级为纯离线评测，保证服务可用性。
评测结果落 SQLite 历史库并导出 Markdown / HTML / JSON 三份报告。
"""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from .. import config as _config
from ..config import CHAT, EMBEDDING, RAGAS, RETRIEVE_MODES
from ..evaluation import (
    CITATION_PASS,
    HALLUCINATION_FAIL,
    RECALL_PASS,
    bleu_score,
    citation_metrics,
    generate_answer,
    rank_files,
    retrieval_metrics,
    rouge_l,
)
from ..llm import make_chat_llm
from ..retriever import build_retriever, rerank_documents
from . import gate as _gate
from . import store as _store
from .dataset import dataset_from_cases

# ragas 指标名 -> （模块，类名）；延迟导入，ragas 缺失时走降级路径
_RAGAS_METRICS = {
    "faithfulness": "Faithfulness",
    "answer_relevancy": "AnswerRelevancy",
    "context_precision": "ContextPrecision",
    "context_recall": "ContextRecall",
    "answer_correctness": "AnswerCorrectness",
}
# 单条用例的 ragas 卡点阈值（低于此值判不通过，独立于全局门禁）
_CASE_FLOOR = {"faithfulness": 0.5, "answer_relevancy": 0.5}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _num(value) -> float | None:
    """把 ragas 返回值（可能为 numpy / nan）安全转成 4 位小数。"""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 4)


# --------------------------------------------------------------------------- #
# 依赖准备
# --------------------------------------------------------------------------- #
def get_status() -> dict:
    """评测能力自检：ragas 是否可用、版本、指标与并发配置。"""
    info = {
        "enabled": RAGAS["enabled"],
        "configuredVersion": RAGAS["version"],
        "available": False,
        "installedVersion": None,
        "metrics": list(RAGAS["metrics"]),
        "concurrency": RAGAS["concurrency"],
        "judgeModel": RAGAS["judge_model"],
        "errors": [],
    }
    try:
        import ragas

        info["available"] = True
        info["installedVersion"] = getattr(ragas, "__version__", None)
    except Exception as exc:  # noqa: BLE001 自检不允许抛
        info["errors"].append(str(exc))
    return info


def _build_judge():
    """构建 ragas 评审用 LLM 与 Embedding（复用 config 中的模型 / Key / 地址）。"""
    from openai import AsyncOpenAI, OpenAI
    from ragas.embeddings import OpenAIEmbeddings
    from ragas.llms import llm_factory

    chat_client = OpenAI(
        api_key=RAGAS["judge_api_key"],
        base_url=RAGAS["judge_base_url"],
        timeout=RAGAS["judge_timeout"],
    )
    llm = llm_factory(
        RAGAS["judge_model"],
        provider="openai",
        client=chat_client,
        temperature=float(RAGAS["judge_temperature"]),
        max_tokens=int(RAGAS["judge_max_tokens"]),
    )

    # ragas 的 aembed_text 要求异步客户端，这里必须用 AsyncOpenAI
    emb_client = AsyncOpenAI(
        api_key=EMBEDDING["api_key"],
        base_url=EMBEDDING["base_url"],
        timeout=EMBEDDING["timeout"],
    )
    embeddings = OpenAIEmbeddings(client=emb_client, model=EMBEDDING["model"])
    return llm, embeddings


def _build_metrics(llm, embeddings) -> list:
    """按配置实例化 ragas 指标；answer_relevancy / answer_correctness 需要 embeddings。"""
    from ragas.metrics import collections

    metrics = []
    for name in RAGAS["metrics"]:
        cls_name = _RAGAS_METRICS.get(name)
        if not cls_name:
            continue
        cls = getattr(collections, cls_name, None)
        if cls is None:
            continue
        kwargs = {"llm": llm}
        if name in ("answer_relevancy", "answer_correctness"):
            kwargs["embeddings"] = embeddings
        metrics.append(cls(**kwargs))
    return metrics


# --------------------------------------------------------------------------- #
# 阶段一：并发执行 RAG
# --------------------------------------------------------------------------- #
def _execute_case(retriever, case: dict, mode: str, k: int, llm) -> dict:
    """跑单条用例的检索 + 生成，产出 ragas 所需的 contexts / response 与离线指标。"""
    question = (case.get("question") or "").strip()
    expected_answer = case.get("expected_answer") or ""
    expected_docs = case.get("expected_docs") or []
    cfg = RETRIEVE_MODES.get(mode) or RETRIEVE_MODES["deep"]

    out = {
        "id": case.get("id"),
        "group": case.get("group") or "通用",
        "question": question,
        "expectedAnswer": expected_answer,
        "expectedDocs": expected_docs,
        "answer": "",
        "contexts": [],
        "rankedDocs": [],
        "rawCount": 0,
        "recallAtK": None,
        "precisionAtK": None,
        "mrr": None,
        "hitAtK": None,
        "bleu": None,
        "rougeL": None,
        "citationAccuracy": None,
        "hallucinationRate": None,
        "unsupported": [],
        "latencyMs": 0,
        "errorMsg": None,
    }
    if not question:
        out["errorMsg"] = "问题为空"
        return out

    t0 = time.perf_counter()
    try:
        nodes = retriever.retrieve(question)
        out["rawCount"] = len(nodes)
        if cfg.use_rerank and nodes:
            nodes = rerank_documents(question, nodes, cfg.rerank_top_k)
        keep = cfg.rerank_top_k if cfg.use_rerank else cfg.retrieve_top_k
        ctx_nodes = nodes[:keep]

        ranked = rank_files(nodes)
        out["rankedDocs"] = [r["fileName"] for r in ranked]
        out.update(retrieval_metrics(ranked, expected_docs, k))

        out["answer"] = generate_answer(llm, question, ctx_nodes)
        out["contexts"] = [n.node.text for n in ctx_nodes]
        out.update(citation_metrics(out["answer"], out["contexts"]))

        if expected_answer.strip():
            out["bleu"] = bleu_score(expected_answer, out["answer"])
            out["rougeL"] = rouge_l(expected_answer, out["answer"])
    except Exception as exc:  # noqa: BLE001 单条失败不影响整批
        out["errorMsg"] = str(exc)
    finally:
        out["latencyMs"] = int((time.perf_counter() - t0) * 1000)
    return out


def _run_rag_stage(index, cases: list[dict], mode: str, k: int) -> list[dict]:
    """线程池并发执行所有用例的检索 + 生成，保持返回顺序与输入一致。"""
    llm = make_chat_llm(streaming=False)
    retriever = build_retriever(index, mode)
    workers = max(1, int(RAGAS["concurrency"]))
    results: list[dict | None] = [None] * len(cases)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_execute_case, retriever, c, mode, k, llm): i
            for i, c in enumerate(cases)
        }
        for fut in as_completed(futures):
            i = futures[fut]
            try:
                results[i] = fut.result()
            except Exception as exc:  # noqa: BLE001 兜底，绝不中断整批
                results[i] = {
                    "id": cases[i].get("id"),
                    "group": cases[i].get("group") or "通用",
                    "question": cases[i].get("question") or "",
                    "errorMsg": str(exc),
                    "unsupported": [],
                    "expectedDocs": cases[i].get("expected_docs") or [],
                    "expectedAnswer": cases[i].get("expected_answer") or "",
                    "contexts": [],
                    "rankedDocs": [],
                }
    return [r or {} for r in results]


# --------------------------------------------------------------------------- #
# 阶段二：ragas 指标
# --------------------------------------------------------------------------- #
# 各指标 ascore 所需字段（ragas 0.4 的 collections 指标签名各异）
_METRIC_ARGS = {
    "faithfulness": ("user_input", "response", "retrieved_contexts"),
    "answer_relevancy": ("user_input", "response"),
    "context_precision": ("user_input", "reference", "retrieved_contexts"),
    "context_recall": ("user_input", "retrieved_contexts", "reference"),
    "answer_correctness": ("user_input", "response", "reference"),
}


async def _ascore_with_retry(metric, sample: dict, sem: asyncio.Semaphore):
    """单指标单样本打分：信号量限流 + 超时 + 指数退避重试，失败返回 None。"""
    args = {k: sample.get(k) for k in _METRIC_ARGS.get(metric.name, ())}
    async with sem:
        for attempt in range(int(RAGAS["max_retries"]) + 1):
            try:
                result = await asyncio.wait_for(
                    metric.ascore(**args), timeout=float(RAGAS["judge_timeout"])
                )
                return metric.name, _num(getattr(result, "value", None))
            except Exception as exc:  # noqa: BLE001 单格失败不拖垮整批
                if attempt >= int(RAGAS["max_retries"]):
                    print(
                        f"  [RAGAS] 指标 {metric.name} 重试 {attempt + 1} 次仍失败："
                        f"{type(exc).__name__}: {exc}",
                        flush=True,
                    )
                    return metric.name, None
                await asyncio.sleep(min(2**attempt, 5))


async def _score_async(samples: list[dict], metrics: list) -> list[dict]:
    """并发跑所有（样本 × 指标）组合，返回逐样本指标字典列表（保持样本顺序）。"""
    sem = asyncio.Semaphore(max(1, int(RAGAS["concurrency"])))
    tasks = [_ascore_with_retry(m, s, sem) for s in samples for m in metrics]
    flat = await asyncio.gather(*tasks)
    n = len(metrics)
    return [
        {flat[i * n + j][0]: flat[i * n + j][1] for j in range(n)}
        for i in range(len(samples))
    ]


def _run_ragas_stage(case_results: list[dict]) -> tuple[list[dict], list[str], str | None]:
    """对阶段一结果跑 ragas 指标，返回 (逐样本分数, 指标名, 错误信息)。"""
    llm, embeddings = _build_judge()
    metrics = _build_metrics(llm, embeddings)
    if not metrics:
        return [], [], "未配置任何可用的 ragas 指标"

    samples = [
        {
            "user_input": r.get("question") or "",
            "response": r.get("answer") or "",
            "retrieved_contexts": r.get("contexts") or [],
            "reference": r.get("expectedAnswer") or "",
        }
        for r in case_results
    ]
    try:
        scores = asyncio.run(_score_async(samples, metrics))
    except Exception as exc:  # noqa: BLE001 ragas 故障降级为离线评测
        return [], [], f"ragas 执行失败：{exc}"

    names = [m.name for m in metrics]
    return scores, names, None


# --------------------------------------------------------------------------- #
# 合并与聚合
# --------------------------------------------------------------------------- #
def _merge_scores(case_results: list[dict], ragas_scores: list[dict], ragas_names: list[str]) -> None:
    """把 ragas 逐样本分数并入用例结果（按 metric.name 对齐）。"""
    for i, case in enumerate(case_results):
        scores = case.setdefault("scores", {})
        row = ragas_scores[i] if i < len(ragas_scores) else {}
        for name in ragas_names:
            scores[name] = _num(row.get(name)) if isinstance(row, dict) else None
        # 离线指标同步进 scores，便于报告与门禁统一取数
        for name in (
            "bleu",
            "rougeL",
            "citationAccuracy",
            "hallucinationRate",
            "recallAtK",
            "precisionAtK",
            "mrr",
        ):
            scores[name] = _num(case.get(name))


def _judge_case(case: dict) -> tuple[bool, str | None]:
    """单条通过判定：离线卡点 + ragas 忠实度 / 相关性卡点。"""
    if case.get("errorMsg"):
        return False, "评测异常"
    reasons = []
    if case.get("recallAtK") is not None and case["recallAtK"] < RECALL_PASS:
        reasons.append("召回不足")
    if case.get("hallucinationRate") is not None and case["hallucinationRate"] > HALLUCINATION_FAIL:
        reasons.append("存在幻觉")
    if case.get("citationAccuracy") is not None and case["citationAccuracy"] < CITATION_PASS:
        reasons.append("引用不准确")
    scores = case.get("scores") or {}
    for metric, floor in _CASE_FLOOR.items():
        value = scores.get(metric)
        if value is not None and value < floor:
            reasons.append("忠实度不足" if metric == "faithfulness" else "答案不相关")
    return (not reasons), ("、".join(reasons) if reasons else None)


def _avg(values: list) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _aggregate(case_results: list[dict], degraded: bool) -> dict:
    """整批聚合：总量 / 通过率 / 各指标均值 / 分组统计 / 门禁结论。"""
    total = len(case_results)
    passed = sum(1 for c in case_results if c.get("passed"))
    metric_names: list[str] = []
    for c in case_results:
        for name in (c.get("scores") or {}):
            if name not in metric_names:
                metric_names.append(name)

    avg = {
        name: _avg([(c.get("scores") or {}).get(name) for c in case_results])
        for name in metric_names
    }
    groups = sorted({c.get("group") or "通用" for c in case_results})
    by_group = {}
    for g in groups:
        sub = [c for c in case_results if (c.get("group") or "通用") == g]
        gp = sum(1 for c in sub if c.get("passed"))
        by_group[g] = {
            "total": len(sub),
            "passed": gp,
            "passRate": round(gp / len(sub), 4) if sub else None,
            "avgRecall": _avg([c.get("recallAtK") for c in sub]),
            "avgHallucination": _avg([c.get("hallucinationRate") for c in sub]),
        }

    summary = {
        "total": total,
        "passed": passed,
        "passRate": round(passed / total, 4) if total else None,
        "avg": avg,
        "byGroup": by_group,
        "degraded": degraded,
    }
    return {"summary": summary, "gate": _gate.evaluate_gate(avg)}


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def run_ragas_evaluation(
    index,
    cases: list[dict],
    mode: str = "deep",
    k: int = 5,
    dataset=None,
    persist: bool | None = None,
) -> dict:
    """跑一次完整评测，返回 run 结果（含 cases / summary / gate / 报告路径）。

    dataset 为 EvalDataset 时沿用其 id/name/version；否则按用例临时生成。
    persist 为 None 时取 config.RAGAS["persist"]。
    """
    started = time.perf_counter()
    if dataset is None:
        dataset = dataset_from_cases(cases, name="临时评测", version="1.0")

    case_results = _run_rag_stage(index, cases, mode, k)

    degraded = False
    ragas_error = None
    ragas_names: list[str] = []
    ragas_scores: list[dict] = []
    if RAGAS["enabled"]:
        try:
            ragas_scores, ragas_names, ragas_error = _run_ragas_stage(case_results)
            if ragas_error:
                degraded = True
        except Exception as exc:  # noqa: BLE001 双保险
            degraded = True
            ragas_error = str(exc)
    else:
        degraded = True
        ragas_error = "ragas 未启用（config.RAGAS['enabled']=false）"

    _merge_scores(case_results, ragas_scores, ragas_names)
    for case in case_results:
        case["passed"], case["failReason"] = _judge_case(case)

    agg = _aggregate(case_results, degraded)
    summary = agg["summary"]
    run_id = uuid.uuid4().hex
    duration_ms = int((time.perf_counter() - started) * 1000)

    run = {
        "runId": run_id,
        "dataset": {
            "id": dataset.id,
            "name": dataset.name,
            "version": dataset.version,
            "caseCount": len(cases),
        },
        "mode": mode,
        "k": k,
        "ragasVersion": RAGAS["version"],
        "ragasEnabled": not degraded,
        "degraded": degraded,
        "errorMsg": ragas_error,
        "createdAt": _now_iso(),
        "durationMs": duration_ms,
        "summary": summary,
        "gate": agg["gate"],
        "cases": case_results,
        "reports": None,
    }

    # 评测结果驱动优化：生成建议清单；auto_optimize_mode=apply 时直接写运行时配置中心
    try:
        from . import optimizer

        run["optimization"] = optimizer.auto_optimize(run)
        applied = run["optimization"].get("applied") or 0
        if applied:
            print(f"  [自动优化] 命中 {applied} 条规则，已写入运行时配置", flush=True)
    except Exception as exc:  # noqa: BLE001 优化失败不能影响评测主流程
        run["optimization"] = {"error": str(exc)}

    if persist is None:
        persist = RAGAS["persist"]
    if persist and cases:
        _store_run(run, dataset)
    return run


def _store_run(run: dict, dataset) -> None:
    """落库 + 同步数据集元信息 + 导出报告（报告失败不影响评测结果）。"""
    try:
        _store.save_run(run)
        _store.upsert_dataset_meta(dataset)
    except Exception as exc:  # noqa: BLE001 落库失败不改变评测结论
        run["errorMsg"] = f"{run.get('errorMsg') or ''}; 落库失败：{exc}".strip(" ;")

    if not RAGAS["report"]:
        return
    try:
        from . import report as _report

        run["reports"] = _report.write_report(run)
    except Exception as exc:  # noqa: BLE001
        run["reports"] = {"error": str(exc)}


# --------------------------------------------------------------------------- #
# 便捷查询
# --------------------------------------------------------------------------- #
def list_datasets() -> list[dict]:
    from .dataset import list_datasets as _list

    return _list()


def load_dataset(dataset_id: str, version: str | None = None):
    from .dataset import load_dataset_by_id

    return load_dataset_by_id(dataset_id, version)


def save_dataset(ds) -> str:
    from .dataset import save_dataset as _save

    path = _save(ds)
    _store.upsert_dataset_meta(ds)
    return str(path)


def list_runs(dataset_id: str | None = None, limit: int = 50) -> list[dict]:
    return _store.list_runs(dataset_id, limit)


def get_run(run_id: str) -> dict | None:
    return _store.get_run(run_id)


def latest_run(dataset_id: str) -> dict | None:
    return _store.latest_run(dataset_id)


def compare_runs(run_ids: list[str]) -> dict:
    return _store.compare_runs(run_ids)


def render_report(run_id: str, fmt: str = "html") -> tuple[str, str]:
    """按格式返回报告内容，供 HTTP 层直接响应。"""
    from . import report as _report

    run = _store.get_run(run_id)
    if not run:
        raise FileNotFoundError(f"评测记录不存在：{run_id}")
    if fmt == "json":
        import json

        return json.dumps(_report.render_json(run), ensure_ascii=False), "application/json"
    if fmt == "markdown":
        return _report.render_markdown(run), "text/markdown; charset=utf-8"
    return _report.render_html(run), "text/html; charset=utf-8"
