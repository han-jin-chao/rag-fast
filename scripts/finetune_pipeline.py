#!/usr/bin/env python
"""Agent 微调落地流水线：一条命令跑完采集 → 增强 → 去重 → 划分 → 质检 → 导出 → 训练 → 评测。

用法：
    python -X utf8 scripts/finetune_pipeline.py
    python -X utf8 scripts/finetune_pipeline.py --out-dir data/finetune --seed 42
    python -X utf8 scripts/finetune_pipeline.py --no-augment

产物（默认 data/finetune/）：
    sft_train.jsonl / sft_valid.jsonl / sft_test.jsonl
    dpo_pairs.jsonl / tool_golden.jsonl / dataset_info.json
    pred_baseline.jsonl / pred_tuned.jsonl / report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from meter_kb.finetune.build_sft import augment  # noqa: E402
from meter_kb.finetune.collect import collect_all  # noqa: E402
from meter_kb.finetune.evaluate import write_preds  # noqa: E402
from meter_kb.finetune.export import export_llama_factory  # noqa: E402
from meter_kb.finetune.light_tune import train_and_eval  # noqa: E402
from meter_kb.finetune.quality import check, dedup, split, stats  # noqa: E402
from meter_kb.finetune.schema import load_tool_specs  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Agent 微调落地流水线")
    parser.add_argument("--out-dir", default="data/finetune", help="产物目录（默认 data/finetune）")
    parser.add_argument("--seed", type=int, default=42, help="随机种子（默认 42）")
    parser.add_argument("--no-augment", action="store_true", help="跳过模板增强")
    parser.add_argument("--epochs", type=int, default=300, help="轻量分类头训练轮数")
    return parser.parse_args()


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def main() -> int:
    args = parse_args()
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    specs = load_tool_specs()

    # 1) 采集
    samples, source_stats = collect_all()
    print("=== 数据来源 ===")
    print(f"golden（人工标注）: {source_stats['golden']} 条")
    audit = source_stats["audit"]
    print(
        f"mcp_audit（线上调用）: {source_stats['mcp_audit']} 条"
        f"（文件 {audit['lines']} 行，其中 {audit['skipped']} 行为握手/非调用事件）"
    )
    trace = source_stats["trace"]
    print(f"traces（线上轨迹）: {source_stats['traces']} 条（traces 表 {trace['rows']} 行）")

    # 2) 增强
    if args.no_augment:
        augmented = list(samples)
        print("=== 增强 ===\n已跳过（--no-augment）")
    else:
        augmented = augment(samples, seed=args.seed)
        augmented_stats = stats(augmented)
        print("=== 增强 ===")
        print(
            f"增强后总数 {augmented_stats['total']} 条，"
            f"synthetic {augmented_stats['synthetic']} 条"
            f"（{_pct(augmented_stats['syntheticRatio'])}），"
            f"工具覆盖 {augmented_stats['toolCount']}/{len(specs)}"
        )

    # 3) 去重
    kept, dropped = dedup(augmented)
    print("=== 去重 ===")
    print(f"去重前 {len(augmented)} 条 → 去重后 {len(kept)} 条，丢弃 {len(dropped)} 条")

    # 4) 分层划分
    split_result = split(kept, seed=args.seed)
    train, valid, test = split_result["train"], split_result["valid"], split_result["test"]
    print("=== 分层划分 ===")
    print(f"train {len(train)} / valid {len(valid)} / test {len(test)}")

    # 5) 质检
    issues = check(kept, specs)
    print("=== 质检 ===")
    print(f"质检问题 {len(issues)} 条")
    for issue in issues[:10]:
        print(f"  - {issue['id']} [{issue['tool']}] {issue['reason']}")

    # 6) 导出
    files = export_llama_factory(out_dir, train, valid, test, specs)
    print("=== 导出 ===")
    for key, path in files.items():
        print(f"  {key}: {path}")

    # 7) 轻量训练 + 评测
    result = train_and_eval(train, test, specs, seed=args.seed, epochs=args.epochs)
    baseline, tuned = result["baseline"], result["tuned"]
    print("=== 指标（test 集）===")
    print(
        "baseline: "
        f"工具准确率 {_pct(baseline['toolAccuracy'])}，"
        f"参数F1 {_pct(baseline['paramF1'])}，"
        f"完全匹配 {_pct(baseline['fullMatch'])}"
    )
    print(
        "tuned:    "
        f"工具准确率 {_pct(tuned['toolAccuracy'])}，"
        f"参数F1 {_pct(tuned['paramF1'])}，"
        f"完全匹配 {_pct(tuned['fullMatch'])}"
    )
    delta = round(tuned["toolAccuracy"] - baseline["toolAccuracy"], 4)
    print(f"工具准确率提升: {delta * 100:+.1f} 个百分点")

    pred_baseline_path = write_preds(out_dir / "pred_baseline.jsonl", result["predictions"]["baseline"])
    pred_tuned_path = write_preds(out_dir / "pred_tuned.jsonl", result["predictions"]["tuned"])

    # 8) 真实 golden 泛化检查：只用合成数据训练，在 16 条人工样本上评测
    synthetic = [sample for sample in kept if sample.get("synthetic")]
    golden = [sample for sample in kept if sample.get("source") == "golden"]
    real_check = None
    if synthetic and golden:
        real_check = train_and_eval(synthetic, golden, specs, seed=args.seed, epochs=args.epochs)
        print("=== 真实 golden 泛化（仅用合成数据训练，评测 16 条人工样本）===")
        print(
            "baseline: "
            f"工具准确率 {_pct(real_check['baseline']['toolAccuracy'])}，"
            f"参数F1 {_pct(real_check['baseline']['paramF1'])}"
        )
        print(
            "tuned:    "
            f"工具准确率 {_pct(real_check['tuned']['toolAccuracy'])}，"
            f"参数F1 {_pct(real_check['tuned']['paramF1'])}"
        )

    # 9) 报告
    report = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "seed": args.seed,
        "sources": source_stats,
        "augment": stats(augmented),
        "dedup": {"before": len(augmented), "after": len(kept), "dropped": len(dropped)},
        "split": split_result["report"],
        "quality": {"issueCount": len(issues), "issues": issues},
        "metrics": {
            "baseline": baseline,
            "tuned": tuned,
            "deltaToolAccuracy": delta,
        },
        "realGoldenCheck": real_check,
        "train": {
            "trainSize": result["trainSize"],
            "testSize": result["testSize"],
            "epochs": result["epochs"],
            "trainSeconds": result["trainSeconds"],
            "vocabSize": result["vocabSize"],
        },
        "outputs": {
            **files,
            "pred_baseline": str(pred_baseline_path),
            "pred_tuned": str(pred_tuned_path),
        },
    }
    report_path = out_dir / "report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("=== 训练 ===")
    print(
        f"训练样本 {result['trainSize']} 条，测试样本 {result['testSize']} 条，"
        f"{result['epochs']} 轮，耗时 {result['trainSeconds']} 秒，词表 {result['vocabSize']}"
    )
    print("=== 输出文件 ===")
    for path in sorted(
        [
            *files.values(),
            str(pred_baseline_path),
            str(pred_tuned_path),
            str(report_path),
        ]
    ):
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
