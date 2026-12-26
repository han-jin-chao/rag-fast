"""专业术语识别 + 人工确认（规则打底 + 可选 LLM 抽候选；纯标准库）。

项目B 场景：工业品 / 电商品类的商品资料、规格书、素材文案里充满型号、规格、
认证、材质等术语，抽取后需要人工确认才能进术语库（避免错误术语污染检索与生成）。

规则优先：命中领域术语词典即高置信（0.95、source="rule"）；规则未命中的可疑片段
（全大写缩写、带连字符型号）标 confidence=0.5、source="pattern_candidate"；
LLM 抽出的领域候选标 confidence=0.6、source="llm_candidate"（默认关闭，不真调）。
LLM 不可用（未开启 / 缺依赖 / 超时 / 解析失败）时完全退回纯规则行为。

人工确认结果落盘 data/rag_guard/term_reviews.jsonl（可用 RAG_GUARD_TERM_LOG 覆盖路径）。

可调开关（os.environ，默认值写死）：
  RAG_GUARD_TERM_LOG   默认 <项目根>/data/rag_guard/term_reviews.jsonl
  RAG_GUARD_LLM_TERMS  默认 "0"；置 "1" 才允许 LLM 抽候选
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

# 领域术语词典：{kind, term(规范名), pattern(正则)}，覆盖型号 / 规格 / 认证 / 材质 / 品类
DOMAIN_TERMS: list[dict] = [
    # 认证 / 资质
    {"kind": "认证", "term": "CE", "pattern": r"(?<![A-Za-z])CE(?![A-Za-z])"},
    {"kind": "认证", "term": "RoHS", "pattern": r"(?i)RoHS"},
    {"kind": "认证", "term": "ISO9001", "pattern": r"(?i)ISO\s*9001"},
    {"kind": "认证", "term": "ISO14001", "pattern": r"(?i)ISO\s*14001"},
    {"kind": "认证", "term": "UL", "pattern": r"(?<![A-Za-z])UL(?![A-Za-z])"},
    {"kind": "认证", "term": "CCC", "pattern": r"(?<![A-Za-z])CCC(?![A-Za-z])"},
    {"kind": "认证", "term": "CMC", "pattern": r"(?<![A-Za-z])CMC(?![A-Za-z])"},
    {"kind": "认证", "term": "CPA", "pattern": r"(?<![A-Za-z])CPA(?![A-Za-z])"},
    {"kind": "认证", "term": "IP65", "pattern": r"(?i)IP\s*6[5-8]"},
    # 材质
    {"kind": "材质", "term": "304不锈钢", "pattern": r"304\s*不锈钢|SUS\s*304"},
    {"kind": "材质", "term": "316L不锈钢", "pattern": r"316L\s*不锈钢|SUS\s*316L"},
    {"kind": "材质", "term": "碳钢", "pattern": r"碳钢|Q235"},
    {"kind": "材质", "term": "黄铜", "pattern": r"黄铜|H62"},
    {"kind": "材质", "term": "铝合金", "pattern": r"铝合金|6061|6063"},
    {"kind": "材质", "term": "聚碳酸酯", "pattern": r"聚碳酸酯|PC\s*外壳"},
    {"kind": "材质", "term": "镀锌", "pattern": r"镀锌|热浸锌"},
    # 规格 / 参数
    {"kind": "规格", "term": "防护等级", "pattern": r"防护等级|IP\s*等级"},
    {"kind": "规格", "term": "额定电流", "pattern": r"额定电流|In\b"},
    {"kind": "规格", "term": "额定电压", "pattern": r"额定电压|Un\b"},
    {"kind": "规格", "term": "准确度等级", "pattern": r"准确度等级|精度等级|0\.[25]S\s*级"},
    {"kind": "规格", "term": "公称压力", "pattern": r"公称压力|PN\s*\d+"},
    {"kind": "规格", "term": "工作温度", "pattern": r"工作温度|温度范围"},
    # 通信 / 接口
    {"kind": "通信", "term": "RS485", "pattern": r"RS-?485"},
    {"kind": "通信", "term": "RS232", "pattern": r"RS-?232"},
    {"kind": "通信", "term": "MODBUS", "pattern": r"(?i)MODBUS(?:-RTU|-TCP)?"},
    {"kind": "通信", "term": "HPLC", "pattern": r"(?i)HPLC|高速载波"},
    {"kind": "通信", "term": "4G", "pattern": r"(?<![A-Za-z0-9])4G(?![A-Za-z0-9])"},
    {"kind": "通信", "term": "NB-IoT", "pattern": r"(?i)NB-?IoT"},
    # 品类 / 业务词
    {"kind": "品类", "term": "三相智能电能表", "pattern": r"三相智能电能表"},
    {"kind": "品类", "term": "单相智能电能表", "pattern": r"单相智能电能表"},
    {"kind": "品类", "term": "专变采集终端", "pattern": r"专变采集终端"},
    {"kind": "业务", "term": "交期", "pattern": r"交期|货期"},
    {"kind": "业务", "term": "MOQ", "pattern": r"(?i)\bMOQ\b|最小起订量"},
]

# 规则未命中时的可疑片段：全大写缩写 / 带连字符型号
_SUSPICIOUS_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?<![A-Za-z])[A-Z]{2,6}(?![A-Za-z])"), "缩写"),
    (re.compile(r"\b[A-Za-z]{2,}-\d{2,}\b"), "编号"),
]

# 人工确认落盘路径（项目B 根 / data / rag_guard / term_reviews.jsonl）
_DEFAULT_REVIEW_LOG = (
    Path(__file__).resolve().parents[2] / "data" / "rag_guard" / "term_reviews.jsonl"
)


def _review_log_path() -> Path:
    """审计落盘路径：环境变量可覆盖，默认项目根 data/rag_guard/term_reviews.jsonl。"""
    override = (os.environ.get("RAG_GUARD_TERM_LOG") or "").strip()
    return Path(override) if override else _DEFAULT_REVIEW_LOG


def _env_enabled(name: str, default: bool = False) -> bool:
    """读布尔开关环境变量："1"/"true"/"on"/"yes" 视为开启。"""
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "on", "yes")


def _llm_extract_candidates(text: str, exclude: set[str]) -> list[dict]:
    """LLM 抽领域术语候选接入点：默认关闭，任何异常一律返回 []，绝不抛出。

    开启方式：RAG_GUARD_LLM_TERMS=1。LLM 返回每行一个候选术语，逐行清洗后
    标 confidence=0.6、source="llm_candidate" 交人工确认。
    """
    if not text or not _env_enabled("RAG_GUARD_LLM_TERMS", False):
        return []
    try:
        from ..llm import make_chat_llm
    except Exception:  # noqa: BLE001 缺依赖 / 初始化失败 → 降级
        return []

    exclude_desc = "、".join(sorted(exclude)) if exclude else "（无）"
    prompt = (
        "你是工业品 / 电商领域知识库的术语抽取助手。请从下面文本中抽取属于"
        "「型号、规格、认证、材质、品类、通信接口」领域的专业术语，每行一个，"
        "不要输出普通词汇，不要输出排除列表里已有的术语。\n"
        f"排除列表：{exclude_desc}\n"
        f"文本：{text}\n"
    )
    try:
        llm = make_chat_llm(temperature=0.0, streaming=False)
        out = llm.invoke(prompt)
        raw = str(getattr(out, "content", out) or "")
    except Exception:  # noqa: BLE001 网络 / 超时 / 熔断 / 解析失败 → 降级
        return []

    results: list[dict] = []
    for line in raw.splitlines():
        name = line.strip().lstrip("-*·0123456789.、) ").strip()
        if not name or len(name) > 32 or name.lower() in exclude:
            continue
        results.append(
            {
                "term": name,
                "kind": "未知",
                "matched": name,
                "confidence": 0.6,
                "source": "llm_candidate",
            }
        )
    return results


def extract_terms(text: str) -> list[dict]:
    """抽取领域术语。

    返回 [{term, kind, matched, confidence, source}]：
      · 规则命中 → confidence=0.95, source="rule"；
      · 可疑片段 → confidence=0.5, source="pattern_candidate"；
      · LLM 候选 → confidence=0.6, source="llm_candidate"（默认关闭，无此项）。
    """
    text = text or ""
    terms: list[dict] = []
    seen: set[tuple[str, str]] = set()
    spans: list[tuple[int, int]] = []

    for spec in DOMAIN_TERMS:
        regex = re.compile(spec["pattern"])
        for match in regex.finditer(text):
            matched = match.group(0)
            key = (matched.lower(), spec["kind"])
            if key in seen:
                continue
            seen.add(key)
            spans.append((match.start(), match.end()))
            terms.append(
                {
                    "term": spec["term"],
                    "kind": spec["kind"],
                    "matched": matched,
                    "confidence": 0.95,
                    "source": "rule",
                }
            )

    for regex, kind in _SUSPICIOUS_PATTERNS:
        for match in regex.finditer(text):
            # 跳过已被规则命中的区间
            if any(start <= match.start() and match.end() <= end for start, end in spans):
                continue
            candidate = match.group(0)
            key = (candidate.lower(), kind)
            if key in seen:
                continue
            seen.add(key)
            terms.append(
                {
                    "term": candidate,
                    "kind": kind,
                    "matched": candidate,
                    "confidence": 0.5,
                    "source": "pattern_candidate",
                }
            )

    # LLM 抽候选补充（默认关闭）：按已见术语去重后合流，异常一律退回纯规则
    try:
        seen_terms = {key[0] for key in seen}
        for candidate in _llm_extract_candidates(text, seen_terms):
            name = str(candidate.get("term", "")).strip()
            lowered = name.lower()
            if not name or lowered in seen_terms:
                continue
            seen_terms.add(lowered)
            terms.append(candidate)
    except Exception:  # noqa: BLE001 LLM 合流失败 → 退回纯规则
        pass
    return terms


def needs_human_review(term: dict) -> bool:
    """低置信（<0.8）或候选来源（llm_candidate / pattern_candidate）需人工确认。"""
    if not isinstance(term, dict):
        return False
    return (term.get("confidence", 0) or 0) < 0.8 or term.get("source") in (
        "llm_candidate",
        "pattern_candidate",
    )


def _append_review_log(term: str, decision: str, reviewer: str, record: dict) -> None:
    """把人工确认结果追加写入 jsonl；写失败静默降级（不影响主流程）。"""
    try:
        path = _review_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "term": term,
            "decision": decision,
            "reviewer": reviewer,
            **record,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 落盘失败不阻断
        pass


def apply_human_decision(term: str, decision: str, reviewer: str) -> dict:
    """落一条术语人工确认审计记录。

    decision 取值：
      · confirm → status="confirmed"，confidence=1.0；
      · correct → status="corrected"，source="human"（纠正后的术语由 corrected 字段带出）；
      · delete  → status="deleted"，confidence=0.0；
      · 其它     → status="pending"。
    返回 {term, decision, status, reviewer, confidence, source, ts, log_path}。
    """
    term = (term or "").strip()
    action = (decision or "").strip().lower()
    if action == "confirm":
        status, confidence, source = "confirmed", 1.0, "rule"
    elif action == "correct":
        status, confidence, source = "corrected", 1.0, "human"
    elif action == "delete":
        status, confidence, source = "deleted", 0.0, "rule"
    else:
        status, confidence, source = "pending", 0.0, "rule"

    record = {
        "term": term,
        "decision": action or "pending",
        "status": status,
        "reviewer": (reviewer or "").strip(),
        "confidence": confidence,
        "source": source,
        "ts": datetime.now().isoformat(timespec="seconds"),
        "log_path": str(_review_log_path()),
    }
    _append_review_log(term, action or "pending", record["reviewer"], record)
    return record


__all__ = [
    "DOMAIN_TERMS",
    "extract_terms",
    "needs_human_review",
    "apply_human_decision",
]