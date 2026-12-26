"""生成分组覆盖矩阵：统计各分组的难度/优先级分布与覆盖率。

源数据：data/eval/datasets/meter_golden_v2_base.json
输出：benchmark/results/eval_group_matrix.csv（控制台同时打印 Markdown 表）

优先级映射：hard→P0、medium→P1、easy→P2、缺失→P1。
coverage_rate = 该组条数 / 总条数，保留 4 位小数。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "data/eval/datasets/meter_golden_v2_base.json"
DEFAULT_OUT = ROOT / "benchmark/results/eval_group_matrix.csv"

COLUMNS = ["group", "total", "P0", "P1", "P2", "easy", "medium", "hard", "coverage_rate"]


def priority_of(difficulty: object) -> str:
    """难度 → 优先级：hard→P0、medium→P1、easy→P2、缺失→P1。"""
    if difficulty == "hard":
        return "P0"
    if difficulty == "easy":
        return "P2"
    # medium 或缺失
    return "P1"


def load_cases(source: Path) -> list[dict]:
    data = json.loads(source.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise ValueError(f"源文件缺少 cases 列表：{source}")
    return cases


def build_matrix(cases: list[dict]) -> list[dict]:
    agg: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "P0": 0, "P1": 0, "P2": 0, "easy": 0, "medium": 0, "hard": 0}
    )
    for case in cases:
        group = case.get("group") or "未分组"
        difficulty = case.get("difficulty")
        row = agg[group]
        row["total"] += 1
        row[priority_of(difficulty)] += 1
        if difficulty in ("easy", "medium", "hard"):
            row[difficulty] += 1

    total_all = len(cases)
    rows = []
    for group, row in agg.items():
        rows.append(
            {
                "group": group,
                "total": row["total"],
                "P0": row["P0"],
                "P1": row["P1"],
                "P2": row["P2"],
                "easy": row["easy"],
                "medium": row["medium"],
                "hard": row["hard"],
                "coverage_rate": round(row["total"] / total_all, 4) if total_all else 0.0,
            }
        )
    rows.sort(key=lambda r: r["total"], reverse=True)

    total_row = {
        "group": "TOTAL",
        "total": total_all,
        "P0": sum(r["P0"] for r in rows),
        "P1": sum(r["P1"] for r in rows),
        "P2": sum(r["P2"] for r in rows),
        "easy": sum(r["easy"] for r in rows),
        "medium": sum(r["medium"] for r in rows),
        "hard": sum(r["hard"] for r in rows),
        "coverage_rate": 1.0 if total_all else 0.0,
    }
    rows.append(total_row)
    return rows


def write_csv(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            record = dict(row)
            record["coverage_rate"] = f"{row['coverage_rate']:.4f}"
            writer.writerow(record)


def print_markdown(rows: list[dict]) -> None:
    print("| " + " | ".join(COLUMNS) + " |")
    print("| " + " | ".join(["---"] * len(COLUMNS)) + " |")
    for row in rows:
        cells = [
            str(row["group"]),
            str(row["total"]),
            str(row["P0"]),
            str(row["P1"]),
            str(row["P2"]),
            str(row["easy"]),
            str(row["medium"]),
            str(row["hard"]),
            f"{row['coverage_rate']:.4f}",
        ]
        print("| " + " | ".join(cells) + " |")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成分组覆盖矩阵 CSV 与 Markdown 表")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="源数据集 JSON 路径")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出 CSV 路径")
    args = parser.parse_args(argv)

    source = args.source if args.source.is_absolute() else ROOT / args.source
    out = args.out if args.out.is_absolute() else ROOT / args.out

    if not source.exists():
        print(f"源文件不存在：{source}", file=sys.stderr)
        return 1

    rows = build_matrix(load_cases(source))
    write_csv(rows, out)
    print_markdown(rows)
    print(out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
