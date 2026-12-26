"""意图分类体系 V2 评测脚本。

用法：
    python scripts/eval_intent.py

流程：
  1. 跑 validate_taxonomy() 自检（互斥性 / 完备性），打印 issues（应为空）；
  2. 加载 24 条黄金集，逐条 classify，算准确率 + 按类别 precision/recall + 混淆矩阵；
  3. 打印 5 条典型 explain() 输出；
  4. 输出 taxonomy_table() 供文档引用。

纯标准库实现，不依赖 Milvus / LLM / 网络（LLM 兜底在无配置时自动降级为规则结果）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from meter_kb.rag_guard.intent_taxonomy import (  # noqa: E402
    INTENT_KEYS,
    classify,
    explain,
    spec,
    taxonomy_table,
    validate_taxonomy,
)

_DATASET = _REPO_ROOT / "data" / "eval" / "datasets" / "intent_golden_v1.v1.0.json"

# 5 条典型解释：覆盖易混边界对
_EXPLAIN_IDS = ["i02", "i05", "i16", "i19", "i23"]


def _load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["cases"] if isinstance(data, dict) else data


def _section(title: str) -> None:
    print(f"\n## {title}\n")


def _confusion_matrix(pairs: list[tuple[str, str]]) -> str:
    """pairs: [(expected, predicted)] → Markdown 混淆矩阵。"""
    counts: dict[tuple[str, str], int] = {}
    for exp, pred in pairs:
        counts[(exp, pred)] = counts.get((exp, pred), 0) + 1

    header = "| 期望 \\ 预测 | " + " | ".join(INTENT_KEYS) + " | 合计 |"
    sep = "| --- " * (len(INTENT_KEYS) + 2) + "|"
    rows = [header, sep]
    for exp in INTENT_KEYS:
        cells = [str(counts.get((exp, pred), 0)) for pred in INTENT_KEYS]
        total = sum(counts.get((exp, pred), 0) for pred in INTENT_KEYS)
        rows.append(f"| {exp} | " + " | ".join(cells) + f" | {total} |")
    col_totals = [sum(counts.get((exp, pred), 0) for exp in INTENT_KEYS) for pred in INTENT_KEYS]
    rows.append("| 合计 | " + " | ".join(str(c) for c in col_totals) + f" | {len(pairs)} |")
    return "\n".join(rows)


def _pr_table(pairs: list[tuple[str, str]]) -> str:
    """按类别的 precision / recall / support。"""
    rows = [
        "| 类别 | precision | recall | support |",
        "| --- | --- | --- | --- |",
    ]
    for key in INTENT_KEYS:
        tp = sum(1 for e, p in pairs if e == key and p == key)
        fp = sum(1 for e, p in pairs if e != key and p == key)
        fn = sum(1 for e, p in pairs if e == key and p != key)
        support = tp + fn
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        rows.append(f"| {key} | {prec:.2f} | {rec:.2f} | {support} |")
    return "\n".join(rows)


def main() -> int:
    print("# 意图分类体系 V2 · 评测报告")

    # 1) 自检
    _section("1) 互斥性自检 validate_taxonomy()")
    result = validate_taxonomy()
    if result["ok"]:
        print("ok=True，issues 为空（7 类互斥、字段齐全、有兜底、优先级唯一）。")
    else:
        print(f"ok=False，发现 {len(result['issues'])} 个问题：")
        for it in result["issues"]:
            print(f"- {it}")

    # 2) 逐条分类
    cases = _load_cases(_DATASET)
    pairs: list[tuple[str, str]] = []
    details: list[dict] = []
    for c in cases:
        res = classify(c["question"])
        exp, pred = c["expected_intent"], res["key"]
        pairs.append((exp, pred))
        details.append({"case": c, "res": res, "ok": exp == pred})

    total = len(pairs)
    correct = sum(1 for e, p in pairs if e == p)
    acc = correct / total if total else 0.0

    _section("2) 准确率与分类指标")
    print(f"样本数：{total}；正确：{correct}；**准确率 = {acc:.4f}（{acc * 100:.1f}%）**")
    src_dist: dict[str, int] = {}
    for d in details:
        src_dist[d["res"]["source"]] = src_dist.get(d["res"]["source"], 0) + 1
    print(f"分类来源分布：{src_dist}")

    print("\n### 按类别 precision / recall\n")
    print(_pr_table(pairs))

    print("\n### 混淆矩阵（行=期望，列=预测）\n")
    print(_confusion_matrix(pairs))

    wrong = [d for d in details if not d["ok"]]
    print(f"\n### 错例（{len(wrong)} 条）\n")
    if not wrong:
        print("无错例：24 条全部判对。")
    else:
        for d in wrong:
            c = d["case"]
            print(
                f"- [{c['id']}] 期望 {c['expected_intent']} / 实判 {d['res']['key']}"
                f"（conf={d['res']['confidence']}, src={d['res']['source']}）：{c['question']}"
            )
            print(f"  - explain: {explain(c['question'])}")

    # 3) 典型解释
    _section("3) 典型 explain() 输出（5 条）")
    by_id = {c["id"]: c for c in cases}
    for cid in _EXPLAIN_IDS:
        c = by_id.get(cid)
        if not c:
            continue
        print(f"- [{cid}] {c['question']}")
        print(f"  → {explain(c['question'])}")

    # 4) 分类表
    _section("4) 分类体系表（供文档引用）")
    print(taxonomy_table())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
