#!/usr/bin/env python
"""技能触发测试：静态评分 + 真实结果记录。

两种模式：
  static  用 n-gram 重合度近似判断 description 能否命中 prompt（无需启动 Trae）
  record  读入人工/新会话实测结果，计算 recall / false-trigger

用法：
  python trigger_probe.py --mode static
  python trigger_probe.py --mode static --json
  python trigger_probe.py --mode record --results evals-results.json
  python trigger_probe.py --emit-checklist > trigger-checklist.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+")


def norm(s: str) -> str:
    return PUNCT.sub(" ", s.lower()).strip()


def ngrams(s: str, sizes=(2, 3, 4)) -> set[str]:
    out: set[str] = set()
    for chunk in norm(s).split():
        if len(chunk) <= 4:
            out.add(chunk)
            continue
        for n in sizes:
            for i in range(len(chunk) - n + 1):
                out.add(chunk[i : i + n])
    return out


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    fm, key = {}, None
    for line in parts[1].splitlines():
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and key:
            fm[key] = (fm[key] + " " + line.strip()).strip()
        elif ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            fm[key] = v.strip()
    return fm


def load_skills() -> list[dict]:
    skills = []
    for d in sorted(ROOT.iterdir()):
        f = d / "SKILL.md"
        ev = d / "evals" / "evals.json"
        if not (f.exists() and ev.exists()):
            continue
        fm = parse_frontmatter(f.read_text(encoding="utf-8"))
        try:
            cases = json.loads(ev.read_text(encoding="utf-8")).get("cases", [])
        except json.JSONDecodeError:
            cases = []
        skills.append(
            {
                "name": fm.get("name", d.name),
                "desc": fm.get("description", ""),
                "desc_ng": ngrams(fm.get("description", "")),
                "cases": cases,
            }
        )
    return skills


def build_weights(skills: list[dict]) -> dict[str, float]:
    """IDF 权重：在越多 description 里出现的词，越不代表该技能。"""
    import math
    from collections import Counter

    df: Counter[str] = Counter()
    for s in skills:
        df.update(s["desc_ng"])
    n = max(1, len(skills))
    return {g: math.log(1 + n / (1 + c)) for g, c in df.items()}


def score(prompt: str, desc_ng: set[str], weights: dict[str, float]) -> float:
    pg = ngrams(prompt)
    if not pg:
        return 0.0
    total = sum(weights.get(g, 1.0) for g in pg)
    hit = sum(weights.get(g, 1.0) for g in pg if g in desc_ng)
    return hit / total if total else 0.0


def static_eval(skills: list[dict], threshold: float) -> dict:
    weights = build_weights(skills)
    rows, per_skill = [], []
    for s in skills:
        tp = fp = tn = fn = 0
        for c in s["cases"]:
            sc = score(c.get("prompt", ""), s["desc_ng"], weights)
            pred = sc >= threshold
            want = c.get("type") == "positive"
            rows.append(
                {
                    "skill": s["name"],
                    "id": c.get("id"),
                    "type": c.get("type"),
                    "prompt": c.get("prompt"),
                    "score": round(sc, 3),
                    "predicted": pred,
                    "expected": want,
                    "correct": pred == want,
                }
            )
            if want and pred:
                tp += 1
            elif want and not pred:
                fn += 1
            elif not want and pred:
                fp += 1
            else:
                tn += 1
        per_skill.append(
            {
                "skill": s["name"],
                "positive": tp + fn,
                "negative": fp + tn,
                "recall": round(tp / (tp + fn), 3) if tp + fn else None,
                "false_trigger": round(fp / (fp + tn), 3) if fp + tn else None,
            }
        )
    tp = sum(1 for r in rows if r["expected"] and r["predicted"])
    fn = sum(1 for r in rows if r["expected"] and not r["predicted"])
    fp = sum(1 for r in rows if not r["expected"] and r["predicted"])
    tn = sum(1 for r in rows if not r["expected"] and not r["predicted"])
    return {
        "mode": "static",
        "threshold": threshold,
        "total_cases": len(rows),
        "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "false_trigger": round(fp / (fp + tn), 3) if fp + tn else None,
        "per_skill": per_skill,
        "rows": rows,
    }


def record_eval(results: dict) -> dict:
    """results: {skill: [{id, triggered: bool}, ...]}"""
    out = []
    for skill, cases in results.items():
        tp = fn = fp = tn = 0
        for c in cases:
            trig = bool(c.get("triggered"))
            want = c.get("type", "positive") == "positive"
            if want and trig:
                tp += 1
            elif want and not trig:
                fn += 1
            elif trig:
                fp += 1
            else:
                tn += 1
        out.append(
            {
                "skill": skill,
                "recall": round(tp / (tp + fn), 3) if tp + fn else None,
                "false_trigger": round(fp / (fp + tn), 3) if fp + tn else None,
                "n": len(cases),
            }
        )
    return {"mode": "record", "per_skill": out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="static", choices=["static", "record"])
    ap.add_argument("--threshold", type=float, default=0.40)
    ap.add_argument("--results", default="")
    ap.add_argument("--emit-checklist", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    skills = load_skills()
    if not skills:
        print("未找到技能", file=sys.stderr)
        return 2

    if args.emit_checklist:
        print("# 技能触发测试清单")
        print()
        print("> 在**新会话**中逐条发送，记录是否触发（首行是否出现 `[skill:...]`）。")
        print()
        for s in skills:
            print(f"## {s['name']}")
            print()
            for c in s["cases"]:
                mark = "应触发" if c.get("type") == "positive" else "不应触发"
                print(f"- [ ] `{c.get('id')}` ({mark}) {c.get('prompt')}")
            print()

    if args.mode == "record":
        if not args.results:
            print("--mode record 需要 --results", file=sys.stderr)
            return 2
        report = record_eval(json.loads(Path(args.results).read_text(encoding="utf-8")))
    else:
        report = static_eval(skills, args.threshold)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"触发测试 · mode={report['mode']} · 技能 {len(skills)}")
        print("=" * 70)
        for r in report["per_skill"]:
            rec = r["recall"] if r["recall"] is not None else "-"
            ft = r["false_trigger"] if r["false_trigger"] is not None else "-"
            print(f"  {r['skill']:<30} recall={rec:<6} false_trigger={ft}")
        print("=" * 70)
        if "total_cases" in report:
            print(f"合计 {report['total_cases']} 条 · recall={report['recall']} · "
                  f"false_trigger={report['false_trigger']}（静态近似，非真实路由）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
