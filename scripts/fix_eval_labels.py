"""评测集标注修复：把「答案实际所在文档」补进 expectedDocs，并输出审计明细。

背景（2026-12-26 诊断）：`scripts/build_eval_dataset.py` 的 MAPPING 把「标准问答」的
Q/A 映射到人工指定的主题文档，但 expectedAnswer 是从 source 文档逐字抽取的。
实测 1004 条里 39.6% 的 expectedDocs 不含答案（覆盖率 <0.3），source 覆盖均值 0.82。
文件级严格匹配因此把「检索正确」判成「未命中」。

修复规则（保守，不放宽到无意义）：
  · cs4 = expectedAnswer 的字符 4-gram 在 source 中的覆盖率；
  · ce4 = 同名指标在 expectedDocs 中的最大覆盖率；
  · cs4 >= 0.5 → expectedDocs = 去重(expectedDocs + [source])，即承认两个都是有效来源；
  · cs4 < 0.5 但「关键要素覆盖率」>= 0.6（答案中的数字 / 标准代号 / 术语在文档里）
    → 同样补入 source，method 记为 key_evidence。这类答案是「基于文档推导/改写」，
      4-gram 口径天然偏低（例：潜动试验时间由公式算出，数字 900/3200/220/100 都在文档里）；
  · 两者都低 → 保留原 expectedDocs，labelFlag=answer_not_covered（需人工复核）；
  · 每条写 labelAudit：{docCoverage, sourceCoverage, keyCoverage, method, flag}。

用法：
  python scripts/fix_eval_labels.py                       # 默认读 v2，写 v2_clean
  python scripts/fix_eval_labels.py --out data/eval/datasets/xxx.v1.0.json

退出码：0 成功；1 输入/执行异常。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "meter_kb").exists():
    ROOT = Path("/app")

DEFAULT_IN = ROOT / "data/eval/datasets/meter_golden_v2.v1.0.json"
DEFAULT_OUT = ROOT / "data/eval/datasets/meter_golden_v2_clean.v1.0.json"
DOCS_DIR = ROOT / "data/docs"

MIN_SOURCE_COVERAGE = 0.5
MIN_KEY_COVERAGE = 0.6
NGRAM = 4

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9./\-]{1,}")


def key_elems(text: str) -> set[str]:
    """答案里的「可检索证据」：数字（限值/常数/时间）+ 含字母的编号与术语。"""
    t = text or ""
    elems = set(_NUM_RE.findall(t))
    elems |= {m.lower() for m in _TERM_RE.findall(t)}
    return elems


def key_coverage(answer: str, doc: str) -> float:
    want = key_elems(answer)
    if not want:
        return 0.0
    got = key_elems(doc)
    return round(len(want & got) / len(want), 4)


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def ngrams(text: str, n: int = NGRAM) -> set[str]:
    s = _norm(text)
    return {s[i : i + n] for i in range(max(0, len(s) - n + 1))}


def coverage(answer: str, doc: str) -> float:
    ag = ngrams(answer)
    if not ag:
        return 0.0
    return round(len(ag & ngrams(doc)) / len(ag), 4)


def build_doc_index(docs_dir: Path) -> dict[str, list[Path]]:
    idx: dict[str, list[Path]] = {}
    if not docs_dir.exists():
        return idx
    for p in docs_dir.rglob("*"):
        if p.is_file():
            idx.setdefault(p.name.lower(), []).append(p)
    return idx


def read_doc(idx: dict[str, list[Path]], name: str) -> str:
    hits = idx.get(Path(str(name)).name.lower())
    if not hits:
        return ""
    try:
        return hits[0].read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="评测集标注修复")
    parser.add_argument("--dataset", default=str(DEFAULT_IN))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--docs-dir", default=str(DOCS_DIR))
    parser.add_argument("--report", default=str(ROOT / "data/eval/reports/label_audit.md"))
    args = parser.parse_args(argv)

    src = Path(args.dataset)
    if not src.exists():
        print(f"数据集不存在：{src}", file=sys.stderr)
        return 1
    raw = json.loads(src.read_text(encoding="utf-8"))
    cases = raw.get("cases") if isinstance(raw, dict) else raw
    if not isinstance(cases, list):
        print("数据集格式非法（缺少 cases 列表）", file=sys.stderr)
        return 1

    idx = build_doc_index(Path(args.docs_dir))
    if not idx:
        print(f"文档目录为空或不存在：{args.docs_dir}", file=sys.stderr)
        return 1

    stats = {"fixed": 0, "rescued_by_key": 0, "not_covered": 0, "no_source": 0}
    low_confidence: list[dict] = []

    for case in cases:
        answer = str(case.get("expectedAnswer") or "")
        source = str(case.get("source") or "")
        docs = [str(d) for d in (case.get("expectedDocs") or [])]
        if not answer or not source:
            stats["no_source"] += 1
            case["labelAudit"] = {"flag": "no_source"}
            continue

        original = [str(d) for d in (case.get("expectedDocsOriginal") or [])] or docs
        doc_text = read_doc(idx, source)
        ce = max([coverage(answer, read_doc(idx, d)) for d in original] or [0.0])
        cs = coverage(answer, doc_text)
        kc = max(
            [key_coverage(answer, doc_text)]
            + [key_coverage(answer, read_doc(idx, d)) for d in original]
        )

        audit = {
            "docCoverage": ce,
            "sourceCoverage": cs,
            "keyCoverage": kc,
            "flag": "ok",
            "method": "exact_4gram",
        }
        if cs >= MIN_SOURCE_COVERAGE:
            method = "exact_4gram"
        elif kc >= MIN_KEY_COVERAGE:
            method = "key_evidence"
        else:
            method = None

        if method:
            audit["method"] = method
            merged = list(dict.fromkeys(original + [source]))
            if set(merged) - set(original):
                case["expectedDocsOriginal"] = original
                case["expectedDocs"] = merged
            else:
                case["expectedDocs"] = original
            stats["fixed" if method == "exact_4gram" else "rescued_by_key"] += 1
        else:
            audit["flag"] = "answer_not_covered"
            case["expectedDocs"] = original
            stats["not_covered"] += 1
            if len(low_confidence) < 80:
                low_confidence.append(
                    {
                        "id": case.get("id"),
                        "group": case.get("group"),
                        "question": str(case.get("question") or "")[:60],
                        "expectedDocs": original,
                        "source": source,
                        "docCoverage": ce,
                        "sourceCoverage": cs,
                        "keyCoverage": kc,
                    }
                )
        case["labelAudit"] = audit

    out_cases = cases
    if isinstance(raw, dict):
        raw["cases"] = out_cases
        raw["id"] = Path(args.out).name.split(".v", 1)[0]
        raw["name"] = f"{raw.get('name', '电表知识库黄金评测集')}（标注修复版）"
        raw["description"] = (
            "在 v2 基础上修复 expectedDocs：答案在 source 中覆盖率 ≥0.5 时，"
            "把 source 并入 expectedDocs（保留原值于 expectedDocsOriginal）；"
            "并逐条写入 labelAudit 便于审计。"
        )
        payload = raw
    else:
        payload = out_cases

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    total = len(cases)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 评测集标注修复报告",
        "",
        f"- 输入：`{src}`",
        f"- 输出：`{out}`",
        f"- 用例总数：{total}",
        f"- 4-gram 覆盖 ≥0.5，补入 source：{stats['fixed']}（{stats['fixed'] / total:.1%}）",
        f"- 4-gram <0.5 但关键要素覆盖 ≥0.6，补入 source：{stats['rescued_by_key']}（{stats['rescued_by_key'] / total:.1%}）",
        f"- 两者都低（需人工复核）：{stats['not_covered']}（{stats['not_covered'] / total:.1%}）",
        f"- 缺失 source/answer：{stats['no_source']}",
        "",
        "## 低置信用例（前 80 条）",
        "",
        "| id | group | docCoverage | sourceCoverage | keyCoverage | question |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in low_confidence:
        lines.append(
            f"| {item['id']} | {item['group']} | {item['docCoverage']} | "
            f"{item['sourceCoverage']} | {item['keyCoverage']} | "
            f"{item['question'].replace('|', '/')} |"
        )
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"fixed={stats['fixed']} rescued_by_key={stats['rescued_by_key']} "
          f"not_covered={stats['not_covered']} no_source={stats['no_source']}")
    print(f"report={report}")
    print(out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
