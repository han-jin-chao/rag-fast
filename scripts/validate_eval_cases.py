"""校验评测集 cases 数据质量，输出 Markdown 报告。

源：data/eval/datasets/meter_golden_v2_base.json
报告：benchmark/results/eval_cases_validation.md

退出码：有硬失败（question 空 / expectedDocs 空 / id 重复 / group 非法）→ 1，否则 0。
只读源文件，不写源文件。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "data/eval/datasets/meter_golden_v2_base.json"
DEFAULT_OUT = ROOT / "benchmark/results/eval_cases_validation.md"

KNOWN_GROUPS = [
    "准确度等级",
    "误差检定",
    "通信规约",
    "故障码",
    "选型参数",
    "招投标",
    "接线安装",
    "运维检修",
    "防窃电",
    "网络安全",
    "质量体系",
    "项目管理",
    "标准法规",
    "出口合规",
]
DIFFICULTIES = {"easy", "medium", "hard"}
MAX_EXAMPLES = 3
MAX_FAILURES = 20


def add(checks: list[dict], name: str, passed: bool, count: int, examples: list[str], hard: bool) -> None:
    checks.append(
        {"name": name, "passed": passed, "count": count, "examples": examples[:MAX_EXAMPLES], "hard": hard}
    )


def validate(cases: list[dict], min_q: int, min_a: int) -> tuple[list[dict], list[dict], Counter]:
    checks: list[dict] = []
    failures: list[dict] = []  # {id, field, issue, hard}

    def fail(cid: str, field: str, issue: str, hard: bool) -> None:
        failures.append({"id": cid, "field": field, "issue": issue, "hard": hard})

    total = len(cases)
    group_counter = Counter(c.get("group", "") for c in cases)

    # 1. question 非空且长度 >= min_q（空 = 硬失败）
    q_empty, q_short = [], []
    for c in cases:
        q = c.get("question") or ""
        q = q.strip() if isinstance(q, str) else ""
        if not q:
            q_empty.append(c.get("id", "?"))
        elif len(q) < min_q:
            q_short.append(c.get("id", "?"))
    for cid in q_empty:
        fail(cid, "question", "为空", True)
    for cid in q_short:
        fail(cid, "question", f"长度 < {min_q}", False)
    add(
        checks,
        f"question 非空且长度 >= {min_q}",
        not q_empty and not q_short,
        len(q_empty) + len(q_short),
        q_empty + q_short,
        bool(q_empty),
    )

    # 2. expectedAnswer 非空且长度 >= min_a（软失败）
    a_empty, a_short = [], []
    for c in cases:
        a = c.get("expectedAnswer") or ""
        a = a.strip() if isinstance(a, str) else ""
        if not a:
            a_empty.append(c.get("id", "?"))
        elif len(a) < min_a:
            a_short.append(c.get("id", "?"))
    for cid in a_empty:
        fail(cid, "expectedAnswer", "为空", False)
    for cid in a_short:
        fail(cid, "expectedAnswer", f"长度 < {min_a}", False)
    add(
        checks,
        f"expectedAnswer 非空且长度 >= {min_a}",
        not a_empty and not a_short,
        len(a_empty) + len(a_short),
        a_empty + a_short,
        False,
    )

    # 3. expectedDocs 为非空数组（硬失败）
    docs_bad = []
    for c in cases:
        docs = c.get("expectedDocs")
        if not isinstance(docs, list) or not docs:
            docs_bad.append(c.get("id", "?"))
    for cid in docs_bad:
        fail(cid, "expectedDocs", "非非空数组", True)
    add(checks, "expectedDocs 为非空数组", not docs_bad, len(docs_bad), docs_bad, True)

    # 4. group 非空且属于已知 14 分组（硬失败）
    group_bad = []
    known = set(KNOWN_GROUPS)
    for c in cases:
        g = c.get("group") or ""
        g = g.strip() if isinstance(g, str) else ""
        if not g or g not in known:
            group_bad.append(c.get("id", "?"))
    for cid in group_bad:
        fail(cid, "group", "为空或不在已知分组", True)
    add(checks, "group 非空且属于已知分组", not group_bad, len(group_bad), group_bad, True)

    # 5. difficulty ∈ {easy, medium, hard}（软失败）
    diff_bad = []
    for c in cases:
        d = c.get("difficulty")
        if d not in DIFFICULTIES:
            diff_bad.append(c.get("id", "?"))
    for cid in diff_bad:
        fail(cid, "difficulty", "取值非法", False)
    add(checks, "difficulty ∈ {easy, medium, hard}", not diff_bad, len(diff_bad), diff_bad, False)

    # 6. question 去重后无重复（软失败）
    q_counter = Counter(
        (c.get("question") or "").strip() if isinstance(c.get("question"), str) else ""
        for c in cases
    )
    dup_q = {q: n for q, n in q_counter.items() if n > 1}
    dup_q_count = sum(n - 1 for n in dup_q.values())
    dup_rate = (dup_q_count / total * 100) if total else 0.0
    dup_q_ids = [c.get("id", "?") for c in cases if (c.get("question") or "").strip() in dup_q]
    for cid in dup_q_ids:
        fail(cid, "question", "重复", False)
    add(
        checks,
        "question 去重后无重复",
        not dup_q,
        dup_q_count,
        dup_q_ids,
        False,
    )
    checks[-1]["dup_rate"] = dup_rate
    checks[-1]["dup_groups"] = len(dup_q)

    # 7. id 唯一（硬失败）
    id_counter = Counter(c.get("id", "") for c in cases)
    dup_ids = [i for i, n in id_counter.items() if n > 1]
    dup_id_rows = [c.get("id", "?") for c in cases if c.get("id", "") in dup_ids]
    for cid in dup_id_rows:
        fail(cid, "id", "重复", True)
    add(checks, "id 唯一", not dup_ids, len(dup_id_rows), dup_ids, True)

    return checks, failures, group_counter


def render_report(source: Path, total: int, group_count: int, checks: list[dict],
                  failures: list[dict], group_counter: Counter) -> str:
    lines: list[str] = []
    lines.append("# 评测集校验报告")
    lines.append("")
    lines.append(f"- 源文件：`{source}`")
    lines.append(f"- 总条数：**{total}**")
    lines.append(f"- 分组数：**{group_count}**（已知 {len(KNOWN_GROUPS)}）")
    lines.append("")

    lines.append("## 校验总览")
    lines.append("")
    lines.append("| 校验项 | 结果 | 失败数量 | 示例 |")
    lines.append("| --- | --- | ---: | --- |")
    for c in checks:
        mark = "通过" if c["passed"] else "失败"
        if not c["passed"] and c["hard"]:
            mark = "失败(硬)"
        extra = ""
        if "dup_rate" in c:
            extra = f"（重复率 {c['dup_rate']:.2f}%，重复问题 {c['dup_groups']} 组）"
        examples = "、".join(str(e) for e in c["examples"]) or "-"
        lines.append(f"| {c['name']}{extra} | {mark} | {c['count']} | {examples} |")
    lines.append("")

    lines.append("## 分组分布")
    lines.append("")
    lines.append("| 分组 | 条数 | 占比 |")
    lines.append("| --- | ---: | ---: |")
    for g, n in group_counter.most_common():
        pct = n / total * 100 if total else 0.0
        lines.append(f"| {g} | {n} | {pct:.1f}% |")
    lines.append("")

    lines.append(f"## 失败明细（最多 {MAX_FAILURES} 条）")
    lines.append("")
    if not failures:
        lines.append("无。")
    else:
        lines.append("| case id | 字段 | 问题 | 级别 |")
        lines.append("| --- | --- | --- | --- |")
        for f in failures[:MAX_FAILURES]:
            level = "硬失败" if f["hard"] else "软失败"
            lines.append(f"| {f['id']} | {f['field']} | {f['issue']} | {level} |")
        if len(failures) > MAX_FAILURES:
            lines.append("")
            lines.append(f"_共 {len(failures)} 条失败，仅展示前 {MAX_FAILURES} 条。_")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="校验评测集 cases 数据质量")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help="评测集 JSON 路径")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Markdown 报告输出路径")
    parser.add_argument("--min-answer-len", type=int, default=10, help="expectedAnswer 最小长度")
    parser.add_argument("--min-question-len", type=int, default=8, help="question 最小长度")
    args = parser.parse_args()

    source = Path(args.source)
    if not source.exists():
        print(f"[ERROR] 源文件不存在: {source}", file=sys.stderr)
        return 1

    data = json.loads(source.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    total = len(cases)
    group_counter = Counter(c.get("group", "") for c in cases)
    group_count = len(group_counter)

    checks, failures, group_counter = validate(cases, args.min_question_len, args.min_answer_len)

    report = render_report(source, total, group_count, checks, failures, group_counter)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")

    # stdout 摘要
    print(f"总条数: {total}")
    print(f"分组数: {group_count}")
    for c in checks:
        mark = "通过" if c["passed"] else ("失败(硬)" if c["hard"] else "失败")
        print(f"[{mark}] {c['name']}  失败数={c['count']}")
    print("分组分布(前5):")
    for g, n in group_counter.most_common(5):
        print(f"  {g}: {n}")

    hard_fail = any(not c["passed"] and c["hard"] for c in checks)
    print(out.resolve())
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
