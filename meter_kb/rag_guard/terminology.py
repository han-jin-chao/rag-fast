"""专业术语识别 + 人工确认（规则打底 + 可选 LLM 抽候选）。

规则优先：命中专业术语词典即高置信（0.95）；对规则未命中的可疑片段
（全大写缩写、带连字符编号）标 confidence=0.5、source="pattern_candidate"，
进入人工确认清单；再由 LLM 抽领域候选（confidence=0.6、source="llm_candidate"）
补充。LLM 不可用（缺依赖 / 超时 / 熔断 / 解析失败）时完全退回纯规则行为。
人工确认结果落盘 data/rag_guard/term_reviews.jsonl。
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

# 术语词典：{kind, term(规范名), pattern(正则)}
TERM_PATTERNS: list[dict] = [
    # 故障码
    {"kind": "故障码", "term": "Err-xx", "pattern": r"(?i)\bErr-?\d+\b"},
    # 通信规约 / 协议
    {"kind": "通信规约", "term": "DL/T 645", "pattern": r"DL\s*/?\s*T\s*645(?:-2007)?"},
    {"kind": "通信规约", "term": "DL/T 698", "pattern": r"DL\s*/?\s*T\s*698(?:-\d{4})?"},
    {"kind": "通信协议", "term": "MODBUS", "pattern": r"(?i)MODBUS(?:-RTU|-TCP)?"},
    {"kind": "通信协议", "term": "DLMS/COSEM", "pattern": r"(?i)DLMS\s*/?\s*COSEM"},
    # 准确度等级
    {"kind": "准确度等级", "term": "0.2S/0.5S", "pattern": r"0\.[25]S"},
    {"kind": "准确度等级", "term": "1.0级", "pattern": r"1\.0\s*级"},
    # 电流规格
    {"kind": "电流规格", "term": "Imax", "pattern": r"(?i)Imax"},
    {"kind": "电流规格", "term": "In", "pattern": r"(?<![A-Za-z0-9])I[nN](?![A-Za-z0-9])"},
    # 电气参数 / 单位
    {"kind": "电气参数", "term": "cosφ", "pattern": r"cos\s*[φΦ]"},
    {"kind": "单位", "term": "kWh", "pattern": r"(?i)kWh"},
    {"kind": "单位", "term": "kvarh", "pattern": r"(?i)kvarh?"},
    # 设备
    {"kind": "设备", "term": "CT", "pattern": r"(?<![A-Za-z])CT(?![A-Za-z])"},
    {"kind": "设备", "term": "PT", "pattern": r"(?<![A-Za-z])PT(?![A-Za-z])"},
    # 通信方式
    {"kind": "通信方式", "term": "RS485", "pattern": r"RS-?485"},
    {"kind": "通信方式", "term": "NB-IoT", "pattern": r"(?i)NB-?IoT"},
    {"kind": "通信方式", "term": "载波", "pattern": r"载波"},
    # 功能术语
    {"kind": "功能术语", "term": "需量", "pattern": r"需量"},
    {"kind": "功能术语", "term": "冻结", "pattern": r"[防]?冻结"},
    {"kind": "功能术语", "term": "费控", "pattern": r"费控"},
]

# 规则未命中时的可疑片段：全大写缩写 / 带连字符编号
_SUSPICIOUS_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?<![A-Za-z])[A-Z]{2,6}(?![A-Za-z])"), "缩写"),
    (re.compile(r"\b[A-Za-z]{2,}-\d{2,}\b"), "编号"),
]

# 人工确认落盘路径（项目根 / data / rag_guard / term_reviews.jsonl）
REVIEW_LOG = (
    Path(__file__).resolve().parents[2] / "data" / "rag_guard" / "term_reviews.jsonl"
)


def _llm_extract_candidates(text: str, exclude: set[str]) -> list[dict]:
    """用 LLM 抽领域术语候选（低频 / 后台场景）。

    返回 [{term, kind, matched, confidence=0.6, source="llm_candidate"}]。
    任何异常（未启用 / 缺依赖 / 超时 / 熔断 / 解析失败）一律返回 []，绝不抛出，
    使调用方完全退回纯规则结果。
    """
    if not text:
        return []
    try:
        from ..config import TERMINOLOGY
    except Exception:  # noqa: BLE001 配置不可用 → 降级
        return []
    if not TERMINOLOGY.get("llm_enabled", False):
        return []

    try:
        from pydantic import BaseModel, Field

        from ..llm import make_lite_llm
    except Exception:  # noqa: BLE001 缺依赖 / 初始化失败 → 降级
        return []

    try:
        max_candidates = max(0, int(TERMINOLOGY.get("llm_max_candidates", 8) or 8))
        timeout_s = float(TERMINOLOGY.get("llm_timeout_s", 20.0) or 20.0)
    except Exception:  # noqa: BLE001 配置值非法 → 取默认
        max_candidates, timeout_s = 8, 20.0
    if max_candidates <= 0:
        return []

    class TermCandidate(BaseModel):
        """单条术语候选。"""

        term: str = Field(default="", description="术语原文片段")
        kind: str = Field(default="未知", description="术语类型")
        reason: str = Field(default="", description="判定为术语的理由")

    class TermCandidates(BaseModel):
        """LLM 抽取结果。"""

        candidates: list[TermCandidate] = Field(default_factory=list)

    exclude_desc = "、".join(sorted(exclude)) if exclude else "（无）"
    prompt = (
        "你是电表 / 计量领域知识库的术语抽取助手。请从下面文本中抽取属于"
        "「电表、计量、通信规约、故障码、准确度等级、型号」领域的专业术语。\n"
        "要求：只输出真正的领域术语，不要输出普通词汇、通用词或停用词；"
        "不要输出排除列表里已有的术语；最多输出 "
        f"{max_candidates} 条。\n"
        f"排除列表：{exclude_desc}\n"
        f"文本：{text}\n"
    )

    holder: dict = {}

    def _run() -> None:
        try:
            llm = make_lite_llm(temperature=0.0, streaming=False)
            holder["out"] = llm.with_structured_output(TermCandidates).invoke(prompt)
        except Exception as exc:  # noqa: BLE001 网络 / 超时 / 熔断 / 解析失败 → 降级
            holder["err"] = exc

    thread = threading.Thread(target=_run, daemon=True)
    try:
        thread.start()
        thread.join(timeout=timeout_s)
    except Exception:  # noqa: BLE001
        return []
    if thread.is_alive() or "err" in holder:  # 超时或调用失败 → 降级
        return []

    out = holder.get("out")
    if out is None:
        return []
    raw = getattr(out, "candidates", None)
    if raw is None and isinstance(out, dict):
        raw = out.get("candidates")
    if not raw:
        return []

    results: list[dict] = []
    for item in list(raw)[:max_candidates]:
        term = str(getattr(item, "term", "") or "").strip()
        if not term or term.lower() in exclude:
            continue
        kind = str(getattr(item, "kind", "") or "").strip() or "未知"
        results.append(
            {
                "term": term,
                "kind": kind,
                "matched": term,
                "confidence": 0.6,
                "source": "llm_candidate",
            }
        )
    return results


def extract_terms(text: str) -> list[dict]:
    """抽取专业术语。

    返回 [{term, kind, matched, confidence, source}]：
      · 规则命中 → confidence=0.95, source="rule"；
      · 可疑片段 → confidence=0.5, source="pattern_candidate"；
      · LLM 候选 → confidence=0.6, source="llm_candidate"（不可用则无此项）。
    """
    text = text or ""
    terms: list[dict] = []
    seen: set[tuple[str, str]] = set()
    spans: list[tuple[int, int]] = []

    for spec in TERM_PATTERNS:
        rx = re.compile(spec["pattern"])
        for m in rx.finditer(text):
            matched = m.group(0)
            key = (matched.lower(), spec["kind"])
            if key in seen:
                continue
            seen.add(key)
            spans.append((m.start(), m.end()))
            terms.append(
                {
                    "term": spec["term"],
                    "kind": spec["kind"],
                    "matched": matched,
                    "confidence": 0.95,
                    "source": "rule",
                }
            )

    for rx, kind in _SUSPICIOUS_PATTERNS:
        for m in rx.finditer(text):
            # 跳过已被规则命中的区间
            if any(s <= m.start() and m.end() <= e for s, e in spans):
                continue
            cand = m.group(0)
            key = (cand.lower(), kind)
            if key in seen:
                continue
            seen.add(key)
            terms.append(
                {
                    "term": cand,
                    "kind": kind,
                    "matched": cand,
                    "confidence": 0.5,
                    "source": "pattern_candidate",
                }
            )

    # LLM 抽候选补充（规则打底，LLM 增强）：按已见术语去重后合流；
    # 任何异常 / 不可用都只保留纯规则结果，绝不阻断。
    try:
        seen_terms = {k[0] for k in seen}
        for cand in _llm_extract_candidates(text, seen_terms):
            name = str(cand.get("term", "")).strip()
            key = name.lower()
            if not name or key in seen_terms:
                continue
            seen_terms.add(key)
            terms.append(cand)
    except Exception:  # noqa: BLE001 LLM 合流失败 → 退回纯规则
        pass
    return terms


def needs_human_review(terms: list[dict]) -> bool:
    """存在低置信（<0.8）或候选（llm_candidate / pattern_candidate）术语时需人工确认。"""
    return any(
        (t.get("confidence", 0) or 0) < 0.8
        or t.get("source") in ("llm_candidate", "pattern_candidate")
        for t in terms
    )


def build_review_prompt(terms: list[dict]) -> str:
    """生成给人工确认的清单文本（Markdown 表格）。"""
    lines = [
        "# 专业术语人工确认清单",
        "",
        "| 术语 | 类型 | 原文片段 | 系统判断 | 建议 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for t in terms:
        conf = t.get("confidence", 0) or 0
        source = t.get("source", "")
        if conf >= 0.8 and source == "rule":
            verdict, suggest = "确认", "确认该术语"
        else:
            verdict, suggest = "待人工确认", "请核对术语含义与类型"
        lines.append(
            f"| {t.get('term', '')} | {t.get('kind', '')} | {t.get('matched', '')} "
            f"| {verdict}（置信度 {conf:.2f}，来源 {source}） | {suggest} |"
        )
    lines.append("")
    lines.append("确认方式：对每条术语回复 confirm（确认）/ correct:正确术语（纠正）/ delete（删除）。")
    return "\n".join(lines)


def _append_review_log(original: list[dict], decisions: dict, merged: list[dict]) -> None:
    """把人工确认结果追加写入 jsonl；写失败静默降级（不影响主流程）。"""
    try:
        REVIEW_LOG.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "original": original,
            "decisions": decisions,
            "merged": merged,
        }
        with REVIEW_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 落盘失败不阻断
        pass


def apply_human_decision(terms: list[dict], decisions: dict) -> list[dict]:
    """合并人工确认结果。

    decisions: {术语: {"action": "confirm"|"correct"|"delete", "term"/"corrected": str, "kind": str}}
      · confirm  → status="confirmed", confidence=1.0
      · correct  → 用纠正后的术语替换，status="corrected", source="human"
      · delete   → status="deleted", confidence=0.0
    未出现在 decisions 中的术语标记 status="pending"。
    """
    decisions = decisions or {}
    merged: list[dict] = []
    for t in terms:
        item = dict(t)
        key = item.get("term", "")
        dec = decisions.get(key)
        if dec is None:
            dec = decisions.get(item.get("matched", ""))
        if dec is None:
            item["status"] = "pending"
            merged.append(item)
            continue
        if isinstance(dec, str):
            dec = {"action": dec}
        action = str(dec.get("action", "confirm")).lower()
        if action == "delete":
            item["status"] = "deleted"
            item["confidence"] = 0.0
        elif action == "correct":
            item["term"] = dec.get("term") or dec.get("corrected") or item.get("term")
            if dec.get("kind"):
                item["kind"] = dec["kind"]
            item["status"] = "corrected"
            item["confidence"] = 1.0
            item["source"] = "human"
        else:
            item["status"] = "confirmed"
            item["confidence"] = 1.0
        merged.append(item)

    _append_review_log(terms, decisions, merged)
    return merged
