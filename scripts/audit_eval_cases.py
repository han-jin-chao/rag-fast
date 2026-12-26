"""评估集质量抽检脚本：判断 meter_golden_v2 用例是否「企业级可用」。

不是只看字段有没有，而是抽检 question 完整性、expectedAnswer 具体度、
expectedDocs 路径规范、分组内问题是否高度相似。

用法：
    cd e:\\韩锦超\\工作任务\\rag-fast && python scripts/audit_eval_cases.py

可选：
    --source            源数据集（默认 data/eval/datasets/meter_golden_v2_base.json）
    --out               报告输出路径（默认 benchmark/results/eval_cases_audit.md）
    --sample-per-group  每分组抽检条数（默认 5，固定随机种子 42）

退出码：
    0 = 整体合格率 >= 0.8
    1 = 整体合格率 < 0.8 或执行失败
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import OrderedDict
from pathlib import Path

SEED = 42
# 判定 expectedAnswer「空话」的短语
_EMPTY_TALK = ("见文档", "同上", "见上文", "参见文档", "详见文档", "略")
# 允许 `目录/文件名.md` 或 `文件名.md`
_DOC_RE = re.compile(r"^(?:[^/\\]+/)?[^/\\]+\.md$")


def is_complete_question(q: str) -> bool:
    """完整问句：以 ？/? 结尾，或长度 >= 10。"""
    s = (q or "").strip()
    if not s:
        return False
    if s.endswith("？") or s.endswith("?"):
        return True
    return len(s) >= 10


def is_specific_answer(a: str) -> bool:
    """答案具体：长度 >= 20 且不是空话。"""
    s = (a or "").strip()
    if len(s) < 20:
        return False
    return not any(t in s for t in _EMPTY_TALK)


def is_valid_doc(doc: str) -> bool:
    """expectedDocs 项符合 `目录/文件名.md`（允许无目录）。"""
    return bool(_DOC_RE.match((doc or "").strip()))


def check_case(case: dict, dup_prefixes: set[str]) -> list[str]:
    """返回该用例的失败原因列表（空列表 = 全部通过）。"""
    reasons: list[str] = []
    if not is_complete_question(case.get("question", "")):
        reasons.append("question 非完整问句（无问号且长度<10）")
    if not is_specific_answer(case.get("expectedAnswer", "")):
        reasons.append("expectedAnswer 不具体（长度<20 或为空话）")
    docs = case.get("expectedDocs") or []
    if not docs:
        reasons.append("expectedDocs 为空")
    elif not all(is_valid_doc(d) for d in docs):
        reasons.append("expectedDocs 不符合『目录/文件名.md』")
    q = (case.get("question", "") or "").strip()
    if len(q) >= 12 and q[:12] in dup_prefixes:
        reasons.append("question 前12字与组内其他用例高度相似")
    return reasons


def sample_group(cases: list[dict], n: int) -> list[dict]:
    """固定种子抽样：对每个分组独立取样，保证可复现。"""
    rng = random.Random(SEED)
    pool = sorted(cases, key=lambda c: str(c.get("id", "")))
    if n >= len(pool):
        return pool
    return rng.sample(pool, n)


def audit(source: Path, per_group: int) -> dict:
    data = json.loads(source.read_text(encoding="utf-8"))
    cases = data.get("cases", data if isinstance(data, list) else [])
    if not cases:
        raise SystemExit(f"[ERROR] 数据集为空或格式不符: {source}")

    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for c in cases:
        groups.setdefault(c.get("group", "未分组"), []).append(c)

    report: dict[str, dict] = OrderedDict()
    total_sampled = 0
    total_passed = 0

    for gname, gcases in groups.items():
        # 组内高度相似判定：全组 question 前12字出现 >1 次的为「重复前缀」
        prefix_count: dict[str, int] = {}
        for c in gcases:
            q = (c.get("question", "") or "").strip()
            if len(q) >= 12:
                prefix_count[q[:12]] = prefix_count.get(q[:12], 0) + 1
        dup_prefixes = {p for p, n in prefix_count.items() if n > 1}

        sampled = sample_group(gcases, per_group)
        worst_case = None
        worst_reasons: list[str] = []
        passed = 0
        for c in sampled:
            reasons = check_case(c, dup_prefixes)
            if reasons:
                if len(reasons) > len(worst_reasons):
                    worst_case, worst_reasons = c, reasons
            else:
                passed += 1
        if worst_case is None:
            worst_case = sampled[0]
            worst_reasons = []

        total_sampled += len(sampled)
        total_passed += passed
        rate = passed / len(sampled) if sampled else 0.0
        report[gname] = {
            "group_size": len(gcases),
            "sampled": len(sampled),
            "passed": passed,
            "rate": rate,
            "worst_case": worst_case,
            "worst_reasons": worst_reasons,
        }

    overall = total_passed / total_sampled if total_sampled else 0.0
    weakest = sorted(
        report.items(), key=lambda kv: (kv[1]["rate"], -kv[1]["group_size"])
    )[:3]
    return {
        "total_cases": len(cases),
        "total_groups": len(groups),
        "total_sampled": total_sampled,
        "total_passed": total_passed,
        "overall": overall,
        "groups": report,
        "weakest": weakest,
    }


def render(res: dict, per_group: int, source: Path) -> str:
    lines: list[str] = []
    lines.append("# 评估集质量抽检报告")
    lines.append("")
    lines.append(f"- 源数据：`{source}`")
    lines.append(f"- 用例总数：{res['total_cases']}（{res['total_groups']} 个分组）")
    lines.append(f"- 每分组抽检：{per_group} 条（随机种子 42，可复现）")
    lines.append(f"- 抽检样本总数：{res['total_sampled']}，通过：{res['total_passed']}")
    lines.append(f"- **整体合格率：{res['overall'] * 100:.1f}%**")
    lines.append("")
    lines.append("## 分组 × 抽检数 × 合格率")
    lines.append("")
    lines.append("| 分组 | 组内总数 | 抽检数 | 通过 | 合格率 |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    for gname, g in res["groups"].items():
        lines.append(
            f"| {gname} | {g['group_size']} | {g['sampled']} | "
            f"{g['passed']} | {g['rate'] * 100:.0f}% |"
        )
    lines.append("")
    lines.append("## 各分组最差样本（问题 + 原因）")
    lines.append("")
    for gname, g in res["groups"].items():
        wc = g["worst_case"]
        q = (wc.get("question", "") or "").strip()
        if g["worst_reasons"]:
            reason = "；".join(g["worst_reasons"])
        else:
            reason = "抽检样本全部通过"
        lines.append(f"- **{gname}**（`{wc.get('id', '')}`）：{q}")
        lines.append(f"  - 原因：{reason}")
    lines.append("")
    lines.append("## 汇总：最需补强的 3 个分组")
    lines.append("")
    for gname, g in res["weakest"]:
        lines.append(
            f"- {gname}：合格率 {g['rate'] * 100:.0f}%"
            f"（{g['passed']}/{g['sampled']}）"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="评估集质量抽检")
    ap.add_argument(
        "--source",
        default="data/eval/datasets/meter_golden_v2_base.json",
        help="源数据集路径",
    )
    ap.add_argument(
        "--out",
        default="benchmark/results/eval_cases_audit.md",
        help="报告输出路径",
    )
    ap.add_argument(
        "--sample-per-group", type=int, default=5, help="每分组抽检条数"
    )
    args = ap.parse_args()

    source = Path(args.source)
    if not source.exists():
        print(f"[ERROR] 源文件不存在: {source}")
        return 1

    res = audit(source, args.sample_per_group)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render(res, args.sample_per_group, source), encoding="utf-8"
    )

    print(f"整体合格率: {res['overall'] * 100:.1f}%")
    print("最需补强的 3 个分组:")
    for gname, g in res["weakest"]:
        print(
            f"  - {gname}: {g['rate'] * 100:.0f}% "
            f"({g['passed']}/{g['sampled']})"
        )
    print(str(out.resolve()))
    return 0 if res["overall"] >= 0.8 else 1


if __name__ == "__main__":
    sys.exit(main())
