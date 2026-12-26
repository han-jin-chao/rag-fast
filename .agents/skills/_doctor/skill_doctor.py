"""技能包体检：命名、description、必备章节、脚本可运行、evals 覆盖、路由冲突。

用法：
    python .agents/skills/_doctor/skill_doctor.py            # 人类可读
    python .agents/skills/_doctor/skill_doctor.py --json     # 机器可读
    python .agents/skills/_doctor/skill_doctor.py --strict   # <20 条 evals 也判错

退出码：0 全通过 / 1 有 error / 2 目录不存在
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# 允许词内空格（如「React 最佳实践 / SEO 审计」）；首尾不得为空格
NAME_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9_ -]{1,63}(?<!\s)$")
REQUIRED_SECTIONS = ("## 执行回执", "## 参数", "## 执行流程")
EVAL_MIN = 8
EVAL_TARGET = 20


def parse_frontmatter(text: str) -> dict | None:
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    fm: dict[str, str] = {}
    key: str | None = None
    for line in parts[1].splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line.startswith((" ", "\t")) and key:
            fm[key] = (fm[key] + " " + line.strip()).strip()
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            fm[key] = v.strip()
    return fm


def iter_skills(root: Path):
    for d in sorted(root.iterdir()):
        if d.is_dir() and not d.name.startswith("_") and (d / "SKILL.md").exists():
            yield d


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".agents/skills")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"目录不存在: {root}", file=sys.stderr)
        return 2

    errors: list[str] = []
    warns: list[str] = []
    rows: list[dict] = []

    for d in iter_skills(root):
        f = d / "SKILL.md"
        text = f.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        if not fm:
            errors.append(f"{d.name}: 缺 frontmatter")
            continue

        name = fm.get("name", "")
        desc = fm.get("description", "")
        if name != d.name:
            errors.append(f"{d.name}: name({name}) 与目录名不一致")
        if not NAME_RE.match(name):
            errors.append(f"{d.name}: name 不符合 ^[中文/A-Za-z0-9][中文/A-Za-z0-9_-]{{1,63}}$")
        if not (10 <= len(desc) <= 1024):
            errors.append(f"{d.name}: description 长度 {len(desc)} 不在 10~1024")
        if "适用" not in desc:
            errors.append(f"{d.name}: description 缺「适用」场景说明")
        if "不适用" not in desc and "不用于" not in desc:
            warns.append(f"{d.name}: description 未写负向边界(不适用)")
        if re.search(r"\bI can\b|\byou can use\b", desc.lower()):
            errors.append(f"{d.name}: description 用了第一/二人称")

        for sec in REQUIRED_SECTIONS:
            if sec not in text:
                errors.append(f"{d.name}: 正文缺章节 {sec}")

        ui = fm.get("user-invocable", "true").lower()
        if ui not in ("true", "false"):
            errors.append(f"{d.name}: user-invocable 非法({ui})")

        scripts = sorted((d / "scripts").glob("*.py")) if (d / "scripts").is_dir() else []
        if not scripts:
            warns.append(f"{d.name}: 无 scripts/（纯文档技能可接受）")
        for s in scripts:
            if s.stat().st_size < 200:
                warns.append(f"{d.name}: 脚本过小 {s.name}")

        evals = d / "evals" / "evals.json"
        n_eval = 0
        if not evals.exists():
            errors.append(f"{d.name}: 缺 evals/evals.json")
        else:
            try:
                data = json.loads(evals.read_text(encoding="utf-8"))
                n_eval = len(data.get("cases", []))
                if data.get("skill_name") not in (None, name):
                    errors.append(f"{d.name}: evals.skill_name 与 name 不一致")
                pos = sum(1 for c in data.get("cases", []) if c.get("type") == "positive")
                neg = sum(1 for c in data.get("cases", []) if c.get("type") == "negative")
                if pos < 4 or neg < 2:
                    warns.append(f"{d.name}: evals 正负例不足(pos={pos}, neg={neg})")
            except json.JSONDecodeError:
                errors.append(f"{d.name}: evals.json 解析失败")

        if n_eval < EVAL_MIN:
            errors.append(f"{d.name}: evals 仅 {n_eval} 条（至少 {EVAL_MIN}）")
        elif n_eval < EVAL_TARGET:
            (errors if args.strict else warns).append(
                f"{d.name}: evals {n_eval} 条（目标 {EVAL_TARGET}）"
            )

        rows.append(
            {
                "name": name,
                "dir": d.name,
                "desc_len": len(desc),
                "desc_words": set(desc.lower().split()),
                "scripts": [s.name for s in scripts],
                "evals": n_eval,
                "user_invocable": ui,
            }
        )

    # 路由冲突：description 词集 Jaccard
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            score = jaccard(rows[i]["desc_words"], rows[j]["desc_words"])
            if score > 0.45:
                warns.append(
                    f"路由冲突: {rows[i]['name']} vs {rows[j]['name']} jaccard={score:.2f}"
                )

    for r in rows:
        r.pop("desc_words", None)

    report = {
        "root": str(root),
        "skills": len(rows),
        "errors": errors,
        "warnings": warns,
        "detail": rows,
        "passed": not errors,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"技能包体检 · {root}")
        print("=" * 60)
        for r in rows:
            print(
                f"  {r['name']:<32} desc={r['desc_len']:>4}  "
                f"scripts={len(r['scripts'])}  evals={r['evals']:>2}  "
                f"slash={'Y' if r['user_invocable'] == 'true' else 'N'}"
            )
        print("=" * 60)
        print(f"技能数 {len(rows)} · error {len(errors)} · warn {len(warns)}")
        for e in errors:
            print(f"  [ERROR] {e}")
        for w in warns:
            print(f"  [WARN ] {w}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
