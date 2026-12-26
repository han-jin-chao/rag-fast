"""从「标准问答」知识文档抽取 Q/A，生成 v2 评测集基础部分。

输出：data/eval/datasets/meter_golden_v2_base.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QA_DIR = ROOT / "data/docs/标准问答"
OUT = ROOT / "data/eval/datasets/meter_golden_v2_base.json"

# 文件前缀 → (分组, expectedDocs)
MAPPING = {
    "01": ("准确度等级", ["计量检定/01-准确度等级-A-E-与-0.2S-0.5S-对照.md"]),
    "02": ("误差检定", ["计量检定/02-基本误差限速查表.md"]),
    "03": ("通信规约", ["标准法规/07-DL-T-645-2007-通信协议解读.md"]),
    "04": ("通信规约", ["标准法规/08-DL-T-698-45-2017-面向对象协议.md"]),
    "05": ("故障码", ["故障运维/01-电表故障码Err-01至Err-08.md"]),
    "06": ("选型参数", ["选型与招投标/01-智能电表选型总则.md"]),
    "07": ("招投标", ["选型与招投标/09-国网招标技术规范解读.md"]),
    "08": ("接线安装", ["标准法规/11-DL-T-825-2021-安装接线规则.md"]),
    "09": ("运维检修", ["故障运维/09-载波抄表失败排查SOP.md"]),
    "10": ("防窃电", ["故障运维/15-防窃电手法与检测.md"]),
    "11": ("网络安全", ["标准问答/11-网络安全100问.md"]),
    "12": ("质量体系", ["供应链与质量/09-ISO9001质量体系手册.md"]),
    "13": ("项目管理", ["项目实施/01-智能电表项目交付全流程.md"]),
    "14": ("标准法规", ["标准法规/01-电表标准体系总览.md"]),
    "15": ("出口合规", ["标准法规/13-IEC-62053-与-MID-出口合规.md"]),
}

Q_RE = re.compile(r"^\*\*Q[：:]\s*(.+?)\*\*\s*$")
A_RE = re.compile(r"^A[：:]\s*(.*)$")


def parse_file(path: Path) -> list[tuple[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pairs: list[tuple[str, str]] = []
    q: str | None = None
    a: list[str] = []
    for line in lines:
        mq = Q_RE.match(line.strip())
        if mq:
            if q and a:
                pairs.append((q, " ".join(x.strip() for x in a if x.strip())))
            q = mq.group(1).strip()
            a = []
            continue
        if q is None:
            continue
        ma = A_RE.match(line.strip())
        if ma:
            a.append(ma.group(1))
        elif line.strip().startswith("#") or line.strip().startswith("**Q"):
            continue
        elif line.strip():
            a.append(line.strip())
    if q and a:
        pairs.append((q, " ".join(x.strip() for x in a if x.strip())))
    return pairs


def difficulty(q: str) -> str:
    if any(k in q for k in ("区别", "对比", "为什么", "如何", "怎么", "差异", "边界")):
        return "medium"
    if len(q) > 40:
        return "hard"
    return "easy"


def main() -> None:
    cases: list[dict] = []
    seen: set[str] = set()
    for path in sorted(QA_DIR.glob("*.md")):
        prefix = path.name[:2]
        group, docs = MAPPING.get(prefix, ("综合", [f"标准问答/{path.name}"]))
        for q, a in parse_file(path):
            key = q.strip()
            if not key or key in seen or len(a) < 8:
                continue
            seen.add(key)
            cases.append(
                {
                    "id": f"m{len(cases) + 1:03d}",
                    "group": group,
                    "question": key,
                    "expectedAnswer": a,
                    "expectedDocs": docs,
                    "tags": [group],
                    "difficulty": difficulty(key),
                    "type": "knowledge",
                    "source": f"标准问答/{path.name}",
                }
            )
    dataset = {
        "id": "meter_golden_v2_base",
        "name": "电表知识库黄金评测集 v2 基础部分（标准问答抽取）",
        "version": "1.0",
        "description": "从 15 份标准问答知识文档抽取的真实 Q/A，expectedDocs 指向对应主题文档；用于检索与生成质量回归。",
        "cases": cases,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")
    from collections import Counter

    print("total", len(cases))
    print(Counter(c["group"] for c in cases))
    return 0 if cases else 1


if __name__ == "__main__":
    raise SystemExit(main())
