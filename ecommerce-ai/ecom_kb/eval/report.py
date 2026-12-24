"""评测报告：Markdown + JSON 落盘到 data/eval/reports/。"""

from __future__ import annotations

import json
import time
from pathlib import Path

from ..config import EVAL_REPORTS_DIR


def _resolve_dir(reports_dir: str | Path | None = None) -> Path:
    base = Path(reports_dir) if reports_dir else Path(EVAL_REPORTS_DIR)
    if not base.is_absolute():
        base = Path(__file__).resolve().parent.parent.parent / base
    return base


def render_markdown(result: dict) -> str:
    m = result.get("metrics", {})
    lines: list[str] = []
    lines.append(f"# 评测报告 · {result.get('datasetId')} (v{result.get('datasetVersion')})")
    lines.append("")
    lines.append(f"- **runId**：`{result.get('runId')}`")
    lines.append(f"- **生成时间**：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- **检索模式**：{result.get('mode')}　**top-k**：{result.get('k')}　**并发**：{result.get('workers')}")
    lines.append(f"- **用例数**：{result.get('caseCount')}　**耗时**：{result.get('durationSec')}s")
    lines.append(f"- **LLM-as-judge**：{'已启用' if result.get('judgeEnabled') else '未启用（外部 LLM 不可用，降级为离线指标）'}"
                 f"　**judge 失败数**：{result.get('judgeFailures')}")
    backends = result.get("retrievalBackends") or {}
    if backends:
        lines.append(f"- **检索后端分布**：{backends}")
    lines.append("")
    lines.append("## 一、总体指标")
    lines.append("")
    lines.append(f"**passRate（口径：{result.get('passMetric')} ≥ {result.get('passThreshold')}）= {result.get('passRate')}**")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|------|------|")
    label = {
        "correctness": "LLM 正确性 correctness",
        "faithfulness": "LLM 忠实度 faithfulness",
        "relevance": "LLM 相关性 relevance",
        "bleu": "BLEU-4（离线）",
        "rougeL_f1": "ROUGE-L F1（离线）",
        "recall@k": f"Recall@{result.get('k')}",
        "hit@k": f"Hit@{result.get('k')}",
        "mrr": "MRR",
        "precision@k": f"Precision@{result.get('k')}",
    }
    for key, name in label.items():
        val = m.get(key)
        lines.append(f"| {name} | {'-' if val is None else val} |")
    lines.append("")

    groups = result.get("groups", {})
    if groups:
        lines.append("## 二、分组统计")
        lines.append("")
        lines.append("| 分组 | 用例数 | 正确性均值 | Recall@k | Hit@k |")
        lines.append("|------|--------|------------|----------|-------|")
        for name, g in sorted(groups.items()):
            corr = g.get("correctness")
            lines.append(f"| {name} | {g.get('count')} | {'-' if corr is None else corr} | {g.get('recall@k')} | {g.get('hit@k')} |")
        lines.append("")

    lines.append("## 三、逐用例明细")
    lines.append("")
    lines.append("| id | 分组 | Hit@k | MRR | 正确性 | 忠实度 | 相关性 | BLEU | ROUGE-L | 检索命中 |")
    lines.append("|----|------|-------|-----|--------|--------|--------|------|---------|----------|")
    for c in result.get("cases", []):
        j = c.get("judge") if isinstance(c.get("judge"), dict) else {}
        retrieved = ",".join(c.get("retrievedDocs") or []) or "-"
        lines.append(
            f"| {c.get('id')} | {c.get('group')} | {c.get('hit@k', 0.0)} | {c.get('mrr', 0.0)} | "
            f"{j.get('correctness', '-')} | {j.get('faithfulness', '-')} | {j.get('relevance', '-')} | "
            f"{c.get('bleu', 0.0)} | {c.get('rougeL_f1', 0.0)} | {retrieved} |"
        )
    lines.append("")
    backends = result.get("retrievalBackends") or {}
    backend_note = "ecom_kb.retriever.build_retriever（向量召回 + rerank）"
    if backends and set(backends) == {"local_bm25"}:
        backend_note = "本地 BM25 兜底（外部向量服务不可用）"
    elif backends:
        backend_note = f"混合（{dict(backends)}）"
    lines.append(f"> 说明：检索指标基于 {backend_note}；生成指标由 LLM-as-judge 打分，"
                 "BLEU/ROUGE-L 为离线兜底指标。")
    return "\n".join(lines)


def write_reports(result: dict, reports_dir: str | Path | None = None) -> dict:
    """把评测结果写为 JSON + Markdown，返回落盘路径。"""
    base = _resolve_dir(reports_dir)
    base.mkdir(parents=True, exist_ok=True)
    stem = f"{result.get('datasetId', 'eval')}_{result.get('runId', time.strftime('%Y%m%d-%H%M%S'))}"

    json_path = base / f"{stem}.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    md_path = base / f"{stem}.md"
    md_path.write_text(render_markdown(result), encoding="utf-8")

    return {"json": str(json_path), "markdown": str(md_path)}


def list_reports(reports_dir: str | Path | None = None) -> list[dict]:
    """列出历史评测报告（读取 JSON 的聚合字段）。"""
    base = _resolve_dir(reports_dir)
    if not base.exists():
        return []
    runs: list[dict] = []
    for fp in sorted(base.glob("*.json"), reverse=True):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            runs.append({
                "runId": data.get("runId"),
                "datasetId": data.get("datasetId"),
                "mode": data.get("mode"),
                "k": data.get("k"),
                "caseCount": data.get("caseCount"),
                "passRate": data.get("passRate"),
                "metrics": data.get("metrics"),
                "durationSec": data.get("durationSec"),
                "file": fp.name,
            })
        except Exception:  # noqa: BLE001 坏文件跳过
            continue
    return runs


__all__ = ["render_markdown", "write_reports", "list_reports"]