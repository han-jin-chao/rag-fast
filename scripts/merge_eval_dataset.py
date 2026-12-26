"""合并基础问答与 20 个 part，生成 1000+ 条 v2 评测集并校验。"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "data/eval/datasets/meter_golden_v2_base.json"
PARTS = ROOT / "data/eval/datasets/parts"
OUT = ROOT / "data/eval/datasets/meter_golden_v2.v1.0.json"
DOCS = ROOT / "data/docs"

# 归一化为 10 个业务分组，避免评测中心出现几十个碎片分组
GROUP_MAP = {
    "准确度等级": "计量检定",
    "误差检定": "计量检定",
    "误差限": "计量检定",
    "起动试验": "计量检定",
    "潜动试验": "计量检定",
    "需量检定": "计量检定",
    "时钟": "计量检定",
    "影响量误差": "计量检定",
    "检定条件": "计量检定",
    "装置选配": "计量检定",
    "耐压试验": "计量检定",
    "计量管理": "计量检定",
    "接线安装": "计量检定",
    "通信规约": "通信与采集",
    "通信与采集": "通信与采集",
    "通信排障": "通信与采集",
    "故障码": "故障运维",
    "故障运维": "故障运维",
    "防窃电": "故障运维",
    "网络安全": "故障运维",
    "运维检修": "故障运维",
    "标准法规": "标准与合规",
    "出口合规": "标准与合规",
    "招投标": "标准与合规",
    "选型参数": "选型参数",
    "选型总则": "选型参数",
    "居民单相选型": "选型参数",
    "商业工业三相选型": "选型参数",
    "高压关口选型": "选型参数",
    "光伏选型": "选型参数",
    "充电桩选型": "选型参数",
    "费控选型": "选型参数",
    "特殊环境选型": "选型参数",
    "产品硬件": "产品与硬件",
    "质量体系": "质量与供应链",
    "供应链": "质量与供应链",
    "项目管理": "项目管理",
    "企业管理": "项目管理",
    "项目实施": "项目管理",
    "数据用能": "数据与行业应用",
    "行业应用": "数据与行业应用",
    "培训售后": "培训与售后",
}


def norm(q: str) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:（）()\[\]【】\"'“”‘’]", "", q).lower()


def main() -> None:
    cases: list[dict] = []
    base = json.loads(BASE.read_text(encoding="utf-8"))
    cases.extend(base.get("cases", []))
    for p in sorted(PARTS.glob("part_*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        cases.extend(data.get("cases", []))

    seen: set[str] = set()
    merged: list[dict] = []
    missing_docs: set[str] = set()
    for c in cases:
        q = norm(str(c.get("question", "")))
        if not q or q in seen:
            continue
        seen.add(q)
        c["group"] = GROUP_MAP.get(str(c.get("group", "")), str(c.get("group", "其他")))
        for d in c.get("expectedDocs") or []:
            if not (DOCS / d).exists():
                missing_docs.add(d)
        merged.append(c)

    for i, c in enumerate(merged, 1):
        c["id"] = f"m{i:04d}"

    dataset = {
        "id": "meter_golden_v2",
        "name": "电表知识库黄金评测集 v2（1000+ 条，真实 LLM 重测版）",
        "version": "1.0",
        "description": (
            "覆盖标准法规、计量检定、产品硬件、通信采集、故障运维、选型招投标、供应链质量、"
            "企业SOP、项目实施、数据用能、行业应用、培训售后等 14 个分组的 1000+ 条真实问答，"
            "expectedDocs 指向 300 篇电表知识库文档，用于检索/生成/Agent 回归评测。"
        ),
        "cases": merged,
    }
    OUT.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "total": len(merged),
        "groups": Counter(c.get("group", "未分组") for c in merged),
        "types": Counter(c.get("type", "knowledge") for c in merged),
        "difficulty": Counter(c.get("difficulty", "medium") for c in merged),
        "missing_docs": sorted(missing_docs),
    }
    (ROOT / "data/eval/datasets/meter_golden_v2_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("total", len(merged))
    print("groups", dict(summary["groups"]))
    print("types", dict(summary["types"]))
    print("difficulty", dict(summary["difficulty"]))
    print("missing_docs", summary["missing_docs"])
    return 0 if merged else 1


if __name__ == "__main__":
    raise SystemExit(main())
