"""失败归因：把一条不达标的评测样本定位到 RAG 链路的具体阶段。

做的是「bad case 归因」这一件小事：不改检索、不改指标，只把已有 run 结果
（data/harness/runs/*.json）读进来，按链路顺序判定主因，输出可复核的证据。

阶段（按链路先后，命中第一个即为主因）：
  infra          目标执行报错 / 降级（output.error、extra.degrade_reason）
  retrieval_miss 期望文档一个都没召回到（hitAtK == 0）
  ranking        召回有命中但排序靠后（mrr / ndcgAtK 低于下限）
  generation     有上下文但答案为空（模型没产出）
  fidelity       答案有内容但与上下文不符（幻觉率超限 / 引用准确率过低）
  pass           无以上问题
  unknown        该样本没有任何可用指标，无法判定（不硬猜）

用法：
  python -m meter_kb.harness.attribution --run 781268dab6ad
  python -m meter_kb.harness.attribution --dir data/harness/runs --all --out data/harness/reports/attribution.md
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STAGES = ("infra", "retrieval_miss", "ranking", "generation", "fidelity", "pass", "unknown")

# 指标名在 A 项目里是 camelCase，兼容 snake_case 以免读旧文件失败
_CAMEL = {
    "hit_at_k": ("hitAtK", "hit_at_k"),
    "recall": ("recallAtK", "recall_at_k"),
    "mrr": ("mrr",),
    "ndcg": ("ndcgAtK", "ndcg_at_k"),
    "precision": ("precisionAtK", "precision_at_k"),
    "citation": ("citationAccuracy", "citation_accuracy"),
    "hallucination": ("hallucinationRate", "hallucination_rate"),
}


@dataclass(frozen=True)
class AttributionConfig:
    """判定阈值。默认值按「检索可用 / 生成可用」的经验下界取，可在 CLI 里覆盖。"""

    mrr_floor: float = 0.5
    ndcg_floor: float = 0.5
    hallucination_ceiling: float = 0.2
    citation_floor: float = 0.5
    max_examples: int = 10


def _metric(metrics: dict[str, Any], key: str) -> float | None:
    """按别名取指标值；缺失 / 非数值返回 None。"""
    for name in _CAMEL.get(key, (key,)):
        value = metrics.get(name)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _output(sample: dict[str, Any]) -> dict[str, Any]:
    out = sample.get("output")
    return out if isinstance(out, dict) else {}


def attribute_sample(
    sample: dict[str, Any],
    config: AttributionConfig | None = None,
    target: str = "",
) -> dict[str, Any]:
    """判定单条样本的主因，返回 {sample_id, group, stage, reasons, evidence}。

    ``target`` 决定检查到哪一段：检索目标（retrieval / 含 retrieval 前缀）只看召回与排序，
    不把「没有答案」判成生成失败——那是该目标本来就不产出的东西。
    """
    cfg = config or AttributionConfig()
    retrieval_only = str(target).startswith("retrieval")
    metrics = sample.get("metrics") or {}
    if not isinstance(metrics, dict):
        metrics = {}
    output = _output(sample)
    extra = output.get("extra") if isinstance(output.get("extra"), dict) else {}

    result: dict[str, Any] = {
        "sample_id": str(sample.get("sample_id") or sample.get("case_id") or ""),
        "group": str(sample.get("group") or ""),
        "question": str(sample.get("question") or "")[:60],
        "stage": "unknown",
        "reasons": [],
        "evidence": {},
    }

    # 1) 执行层失败：报错或降级，后面的指标都没有参考价值
    reason = output.get("error") or extra.get("degrade_reason") or sample.get("error")
    if reason:
        result["stage"] = "infra"
        result["reasons"].append(f"执行失败/降级：{str(reason)[:120]}")
        result["evidence"]["error"] = str(reason)[:200]
        return result

    hit = _metric(metrics, "hit_at_k")
    recall = _metric(metrics, "recall")
    if hit is None:
        hit = recall
    mrr = _metric(metrics, "mrr")
    ndcg = _metric(metrics, "ndcg")
    citation = _metric(metrics, "citation")
    hallucination = _metric(metrics, "hallucination")

    has_retrieval = hit is not None or mrr is not None or ndcg is not None
    has_generation = citation is not None or hallucination is not None
    if retrieval_only and not has_retrieval:
        result["reasons"].append("无召回/排序指标，无法归因")
        return result
    if not retrieval_only and not (has_retrieval or has_generation):
        result["reasons"].append("无检索/生成指标，无法归因")
        return result

    result["evidence"] = {
        k: v
        for k, v in {
            "hitAtK": hit,
            "recallAtK": recall,
            "mrr": mrr,
            "ndcgAtK": ndcg,
            "citationAccuracy": citation,
            "hallucinationRate": hallucination,
        }.items()
        if v is not None
    }

    # 2) 召回为空：检索侧没拿到任何期望文档
    if hit is not None and hit <= 0.0:
        result["stage"] = "retrieval_miss"
        result["reasons"].append(f"期望文档未召回（hitAtK={hit:g}）")
        return result

    # 3) 召回到但排序差：先看 mrr，再看 ndcg
    if mrr is not None and mrr < cfg.mrr_floor:
        result["stage"] = "ranking"
        result["reasons"].append(f"命中但排名靠后（mrr={mrr:.2f} < {cfg.mrr_floor:g}）")
        return result
    if ndcg is not None and ndcg < cfg.ndcg_floor:
        result["stage"] = "ranking"
        result["reasons"].append(f"排序质量不足（ndcgAtK={ndcg:.2f} < {cfg.ndcg_floor:g}）")
        return result

    # 4) 生成层：有上下文但没答案（检索目标本来就不产出答案，跳过）
    if not retrieval_only:
        answer = str(output.get("answer") or "").strip()
        contexts = output.get("contexts") or []
        if not answer and contexts:
            result["stage"] = "generation"
            result["reasons"].append(f"有 {len(contexts)} 段上下文但答案为空")
            return result

        # 5) 忠实度：答案与上下文不一致
        if hallucination is not None and hallucination > cfg.hallucination_ceiling:
            result["stage"] = "fidelity"
            result["reasons"].append(
                f"幻觉率超限（{hallucination:.2f} > {cfg.hallucination_ceiling:g}）"
            )
            return result
        if citation is not None and citation < cfg.citation_floor:
            result["stage"] = "fidelity"
            result["reasons"].append(
                f"引用准确率过低（{citation:.2f} < {cfg.citation_floor:g}）"
            )
            return result

    result["stage"] = "pass"
    return result


def attribute_run(
    run: dict[str, Any], config: AttributionConfig | None = None
) -> dict[str, Any]:
    """归因一整个 run（run 为 data/harness/runs/*.json 的内容）。"""
    cfg = config or AttributionConfig()
    samples = run.get("samples") or []
    target = str(run.get("target") or "")
    items = [
        attribute_sample(sample, cfg, target)
        for sample in samples
        if isinstance(sample, dict)
    ]

    counts = {stage: 0 for stage in STAGES}
    by_group: dict[str, dict[str, int]] = {}
    for item in items:
        stage = item["stage"]
        counts[stage] = counts.get(stage, 0) + 1
        group = item["group"] or "default"
        bucket = by_group.setdefault(group, {})
        bucket[stage] = bucket.get(stage, 0) + 1

    failed = len(items) - counts.get("pass", 0)
    unknown = counts.get("unknown", 0)
    examples = [item for item in items if item["stage"] not in ("pass", "unknown")][
        : cfg.max_examples
    ]
    return {
        "experiment_id": str(run.get("experiment_id") or ""),
        "name": str(run.get("name") or ""),
        "target": str(run.get("target") or ""),
        "dataset": str(run.get("dataset") or ""),
        "total": len(items),
        "failed": failed,
        "explained": failed - unknown,
        "explained_ratio": round((failed - unknown) / failed, 4) if failed else None,
        "counts": counts,
        "by_group": by_group,
        "examples": examples,
        "items": items,
    }


def summarize_many(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """把多个 run 的归因结果汇总成一份总量口径（用于「历史全量」看板）。"""
    counts = {stage: 0 for stage in STAGES}
    total = failed = explained = 0
    for report in reports:
        total += report["total"]
        failed += report["failed"]
        explained += report["explained"]
        for stage, value in report["counts"].items():
            counts[stage] = counts.get(stage, 0) + value
    return {
        "runs": len(reports),
        "total": total,
        "failed": failed,
        "explained": explained,
        "explained_ratio": round(explained / failed, 4) if failed else None,
        "counts": counts,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """把归因结果渲染成 Markdown（表 + 失败样例）。"""
    counts = report["counts"]
    total = max(1, report["total"])
    ratio = report["explained_ratio"]
    ratio_text = "-" if ratio is None else f"{ratio:.0%}"
    lines = [
        "# 失败归因报告",
        "",
        f"- 实验：`{report.get('experiment_id') or '-'}` {report.get('name') or ''}",
        f"- 目标 / 数据集：`{report.get('target') or '-'}` / `{report.get('dataset') or '-'}`",
        f"- 样本数：{report['total']}，不达标：{report['failed']}，"
        f"可归因：{report['explained']}（{ratio_text}）",
        "",
        "| 阶段 | 样本数 | 占比 |",
        "| --- | --- | --- |",
    ]
    for stage in STAGES:
        value = counts.get(stage, 0)
        lines.append(f"| {stage} | {value} | {value / total:.0%} |")

    groups = report.get("by_group") or {}
    if groups:
        lines += ["", "| 分组 | 不达标主因分布 |", "| --- | --- |"]
        for group, bucket in groups.items():
            detail = "，".join(
                f"{stage}={value}"
                for stage, value in sorted(bucket.items(), key=lambda kv: -kv[1])
                if stage != "pass"
            )
            lines.append(f"| {group} | {detail or '无'} |")

    examples = report.get("examples") or []
    if examples:
        lines += [
            "",
            "| 样本 | 分组 | 主因 | 证据 |",
            "| --- | --- | --- | --- |",
        ]
        for item in examples:
            reason = "；".join(item["reasons"])[:80]
            lines.append(
                f"| {item['sample_id']} | {item['group'] or '-'} | {item['stage']} | {reason} |"
            )
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _runs_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw)
    # meter_kb/harness/attribution.py -> parents[2] = 项目根
    return Path(__file__).resolve().parents[2] / "data" / "harness" / "runs"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m meter_kb.harness.attribution",
        description="评测失败归因：按 RAG 链路阶段定位不达标样本的主因",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", help="单个实验 ID（文件名去掉 .json）")
    group.add_argument("--all", action="store_true", help="归因目录下全部 run")
    parser.add_argument("--dir", default=None, help="run 目录（默认 data/harness/runs）")
    parser.add_argument("--out", default=None, help="Markdown 报告输出路径")
    parser.add_argument("--json-out", default=None, help="JSON 汇总输出路径")
    parser.add_argument("--mrr-floor", type=float, default=AttributionConfig.mrr_floor)
    parser.add_argument("--ndcg-floor", type=float, default=AttributionConfig.ndcg_floor)
    args = parser.parse_args(argv)

    cfg = AttributionConfig(mrr_floor=args.mrr_floor, ndcg_floor=args.ndcg_floor)
    base = _runs_dir(args.dir)

    if args.run:
        path = base / f"{args.run}.json"
        if not path.is_file():
            print(f"找不到实验文件：{path}", file=sys.stderr)
            return 1
        report = attribute_run(_load(path), cfg)
        print(render_markdown(report))
        summary = None
    else:
        paths = sorted(base.glob("*.json"))
        if not paths:
            print(f"目录下没有 run 文件：{base}", file=sys.stderr)
            return 1
        reports = [attribute_run(_load(p), cfg) for p in paths]
        summary = summarize_many(reports)
        total = max(1, summary["total"])
        print(f"实验数：{summary['runs']}，样本数：{summary['total']}，"
              f"不达标：{summary['failed']}，可归因：{summary['explained']}")
        for stage in STAGES:
            value = summary["counts"].get(stage, 0)
            print(f"  {stage:<14} {value:>6}  {value / total:.1%}")

    # 输出目录只在显式指定时才写，避免污染 data/
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        body = (
            _render_all({"summary": summary, "reports": reports})
            if summary is not None
            else render_markdown(report)
        )
        Path(args.out).write_text(body, encoding="utf-8")
        print(f"报告已写入：{Path(args.out).resolve()}")
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        slim: Any
        if summary is not None:
            slim = {
                "summary": summary,
                "reports": [
                    {k: v for k, v in r.items() if k != "items"} for r in reports
                ],
            }
        else:
            slim = {k: v for k, v in report.items() if k != "items"}
        Path(args.json_out).write_text(
            json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"JSON 已写入：{Path(args.json_out).resolve()}")
    return 0


def _render_all(payload: dict[str, Any]) -> str:
    """全量模式：汇总表 + 每个 run 的阶段分布。"""
    summary = payload["summary"]
    total = max(1, summary["total"])
    ratio = summary["explained_ratio"]
    ratio_text = "-" if ratio is None else f"{ratio:.0%}"
    lines = [
        "# 历史评测失败归因汇总",
        "",
        f"- 实验数：{summary['runs']}，样本数：{summary['total']}，"
        f"不达标：{summary['failed']}，可归因：{summary['explained']}（{ratio_text}）",
        "",
        "| 阶段 | 样本数 | 占比 |",
        "| --- | --- | --- |",
    ]
    for stage in STAGES:
        value = summary["counts"].get(stage, 0)
        lines.append(f"| {stage} | {value} | {value / total:.0%} |")
    lines += ["", "| 实验 | 目标 | 样本 | 不达标 | 主因 |", "| --- | --- | --- | --- | --- |"]
    for report in payload["reports"]:
        top = max(
            ((s, c) for s, c in report["counts"].items() if s != "pass"),
            key=lambda kv: kv[1],
            default=("-", 0),
        )
        lines.append(
            f"| {report['experiment_id']} | {report['target']} | {report['total']} "
            f"| {report['failed']} | {top[0]}={top[1]} |"
        )
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())