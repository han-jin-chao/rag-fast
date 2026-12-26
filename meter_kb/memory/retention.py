"""记忆压缩的信息保证率（Information Retention Score, IRS）。

## 为什么需要它

滚动摘要（rolling summary）是工业界默认做法（Claude Code / Anthropic compaction 都用它），
但它有公认缺陷：**摘要的摘要只是"转述的转述"，精确数字与条款措辞最先被侵蚀**
（见 agent-context.org 的 context compression 指南）。而本项目的对话里恰好大量出现
**故障码（Err-08）、规约号（DL/T 645）、准确度等级（0.5S）、型号（DTZ1352）、阈值数字**——
这些一旦在压缩中丢失，后续回答就会张冠李戴，且用户不会立刻发现。

因此压缩不能只衡量"压得够短"，必须同时衡量"该留的留住了没有"。

## 指标口径（对齐 SAUCE / 双向事实核查）

  · **completeness（recall）** = 原文关键信息项中被摘要保留的比例 → `retention`
  · **faithfulness（precision）** = 摘要中出现的数字/编号能在原文找到的比例 → `1 - fabrication_rate`

拆成 5 类关键信息，分别计 recall，便于定位"到底丢了哪一类"：

  1. `numbers`     数字与量化值（含阈值、误差、容量）——**硬门槛，必须 100% 保留**
  2. `codes`       编号类标识（Err-08 / DL/T 645 / GB/T 17215 / 0.5S / DTZ1352）
  3. `entities`    大写字母+数字混排的型号 / 专有名词
  4. `constraints` 约束与否定（含 不/未/无/禁止/必须/只/不得）
  5. `decisions`   已确认结论（含 确认/决定/采用/结论/已定）

## 匹配口径（严格层 + 语义等价层）

  · **严格层**：逐字包含（忽略大小写 / 空白 / 千分位）+ 同义词归一（确认≈选定、
    采用≈使用、不得≈禁止）+ 前缀命中。数字 / 编号 / 型号只走这一层。
  · **语义等价层**：仅对 `constraints` / `decisions` 启用，用「内容字符召回」
    判断摘要是否换了说法但把内容说到了（LongRecall 的语义等价思路，确定性实现）。
    含数字的片段不走这一层——数字本身就是约束的实质。
  · **降级口径**：BERTScore / 句向量方案需要 torch + 预训练权重（外部依赖），
    本仓库未接入；此处用确定性字符召回替代，不联网、不加载模型。
    宽松命中会在 `paraphrase_matched` 里逐条列出，便于审计是否放水。

## 使用方式

```python
from meter_kb.memory.retention import extract_key_items, score_retention

items = extract_key_items(history_text)
report = score_retention(history_text, summary_text)
# report["irs"]                综合信息保证率（0~1）
# report["passed"]             是否达到门槛
# report["missing"]            缺失项（按类别）
# report["fabricated_numbers"] 摘要里编造的数字
# report["paraphrase_matched"] 靠近义匹配才算保留的项（审计用）
```
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---- 门槛常量（与 config.MEMORY_COMPACT 保持同源语义，这里给模块级默认） ----
DEFAULT_MIN_RETENTION = 0.85  # 综合信息保证率下限
NUMBER_RETENTION_REQUIRED = 1.0  # 数字必须全部保留（硬门槛）
MIN_ITEMS_TO_SCORE = 1  # 关键项少于该值时不算失败（短对话无信息可丢）

# ---- 抽取规则 ----

# 编号类：Err-08 / DL/T 645 / GB/T 17215.321 / IEC 62053-22 / 0.5S / 1.0 级
_CODE_PATTERNS = (
    re.compile(r"\b[A-Za-z]{1,6}[-/ ]?[0-9]{1,5}(?:\.[0-9]+)?\b"),  # Err-08 / DL/T 645
    re.compile(r"\b[0-9]+(?:\.[0-9]+)?[A-Za-z]{1,3}\b"),  # 0.5S / 1.0级
)

# 数字（含千分位、百分号、单位），排除纯编号里的数字（编号单独归类）
# 负向后顾排除英文/斜杠（避免切到 Err-08 里的 08），
# 负向前瞻排除「轮/条/句/步/次/页/行/段/项」——这些是序号不是业务数字，
# 若不排除，40 轮对话会凭空产生 40 个"关键数字"，把保真率稀释到不可用。
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z/-])\d[\d,]*(?:\.\d+)?(?![A-Za-z/-]|轮|条|句|步|次|页|行|段|项)"
)

# 型号：全大写字母开头 + 数字混排（DTZ1352 / DSSD331）
_ENTITY_RE = re.compile(r"\b[A-Z]{2,8}\d{2,8}\b")

# 约束 / 否定：取「关键词 + 紧跟的宾语」片段，而不是整句。
# 原因：摘要是压缩产物，不可能逐字保留整句；按整句比对会 100% 误判丢失。
_CONSTRAINT_RE = re.compile(
    r"(?:不得|必须|只能|只可|不能|禁止|勿|避免|不允许|严禁)[^，。；;！!？?\n]{0,24}"
)

# 已确认结论：同样取片段粒度
_DECISION_RE = re.compile(
    r"(?:确认|决定|采用|敲定|拍板|已定|确定|结论为|定为)[^，。；;！!？?\n]{0,24}"
)

# 消息角色前缀（对话历史里每行是 "human: ..." / "ai: ..."）
_MSG_PREFIX_RE = re.compile(r"^\s*(?:human|ai|user|assistant|system|tool)\s*[:：]\s*", re.I)

# 句子切分（用于去重与输出）
_SENT_RE = re.compile(r"(?<=[。！？\n])")

# ---- 语义等价归一（降低「同义改写被误判为信息丢失」）----
# 规范依据：LongRecall（arxiv 2508.15085）在词法过滤之外还要做**语义等价**判定；
# 摘要是压缩产物，常把「确认采用 DTZ1352」写成「选定使用 DTZ1352」，
# 逐字比对会把这种"换了说法但信息没丢"误判成丢失，进而触发无谓的回退。
#
# 降级口径（显式声明）：BERTScore / 句向量这类嵌入方案需要 torch + 预训练权重，
# 属外部依赖，本仓库未接入；此处用**确定性同义词归一 + 字符 bigram 相似度**替代，
# 不引入网络下载与模型加载。
_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("确认", "确定", "选定", "敲定", "拍板", "定为", "已定"),
    ("采用", "使用", "选用", "改用"),
    ("禁止", "不得", "严禁", "不允许", "不能", "勿"),
    ("必须", "必需", "务必"),
    ("只能", "只可", "仅可", "仅限"),
)
_SYNONYM_MAP: dict[str, str] = {v: g[0] for g in _SYNONYM_GROUPS for v in g}
# 长词优先替换，避免「不允许」被先切成「不」+「允许」而漏配
_SYNONYM_RE = re.compile(
    "|".join(sorted((re.escape(k) for k in _SYNONYM_MAP), key=len, reverse=True))
)

# 近义相似度门槛：只对「约束/结论」这类散文片段启用。
# 数字 / 编号 / 型号必须逐字一致（差一个字符就是另一个量），绝不做模糊匹配；
# 即便约束里提到的数字被改写，也会被「数字硬门槛」单独拦下，不会因本层放水而漏过。
PARAPHRASE_SIM_THRESHOLD = 0.7
_PARAPHRASE_KINDS = ("constraints", "decisions")
# 参与近义比对的字符：去掉空白、标点与数字（数字走严格层）
_CHAR_NOISE_RE = re.compile(r"[\s,，。；;、：:！!？?（）()\[\]【】\"'“”‘’·—\-/]")


@dataclass
class RetentionReport:
    """一次压缩的信息保证率报告。"""

    irs: float  # 综合信息保证率
    retention: float  # 总 recall
    number_retention: float
    code_retention: float
    entity_retention: float
    constraint_retention: float
    decision_retention: float
    fabrication_rate: float  # 摘要中编造数字的比例
    total_items: int
    kept_items: int
    missing: dict = field(default_factory=dict)
    fabricated_numbers: list = field(default_factory=list)
    # 靠「同义/近义」而非逐字命中而算作保留的项（逐条列出，便于审计宽松匹配是否放水）
    paraphrase_matched: list = field(default_factory=list)
    passed: bool = False
    reasons: list = field(default_factory=list)
    # 以「原始全文」为基准的严格分数（当基准已被 L0~L5 裁剪且裁剪部分可回取时才有值）
    strict_irs: float | None = None
    strict_retention: float | None = None

    def to_dict(self) -> dict:
        return {
            "irs": round(self.irs, 4),
            "retention": round(self.retention, 4),
            "number_retention": round(self.number_retention, 4),
            "code_retention": round(self.code_retention, 4),
            "entity_retention": round(self.entity_retention, 4),
            "constraint_retention": round(self.constraint_retention, 4),
            "decision_retention": round(self.decision_retention, 4),
            "fabrication_rate": round(self.fabrication_rate, 4),
            "total_items": self.total_items,
            "kept_items": self.kept_items,
            "missing": self.missing,
            "fabricated_numbers": self.fabricated_numbers,
            "paraphrase_matched": self.paraphrase_matched,
            "passed": self.passed,
            "reasons": self.reasons,
            "strict_irs": None if self.strict_irs is None else round(self.strict_irs, 4),
            "strict_retention": (
                None if self.strict_retention is None else round(self.strict_retention, 4)
            ),
        }


def _normalize_number(raw: str) -> str:
    """数字归一：去掉千分位逗号、去掉无意义前导零，便于匹配。"""
    s = raw.replace(",", "").strip()
    if "." in s:
        int_part, dec_part = s.split(".", 1)
        int_part = int_part.lstrip("0") or "0"
        return f"{int_part}.{dec_part}"
    return s.lstrip("0") or "0"


def _sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_RE.split(text or "")]
    return [p for p in parts if p]


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it and it not in seen:
            seen.add(it)
            out.append(it)
    return out


def _clauses(text: str, pattern: re.Pattern) -> list[str]:
    """按片段粒度抽取（finditer 保留每段边界，去角色前缀）。

    不要写成 ``"".join(pattern.findall(text))``——那会把多段拼成一句，
    导致角色前缀和相邻消息粘在一起（真实对话里踩过这个坑）。
    """
    out: list[str] = []
    for m in pattern.finditer(text or ""):
        seg = _MSG_PREFIX_RE.sub("", m.group(0)).strip(" ，。；;、")
        if len(seg) >= 4:
            out.append(seg)
    return out


def extract_key_items(text: str) -> dict[str, list[str]]:
    """从文本抽取 5 类关键信息项（确定性规则，不依赖模型）。

    :return: {"numbers": [...], "codes": [...], "entities": [...],
              "constraints": [...], "decisions": [...]}
    """
    raw = text or ""
    # 先剥离缓存/哈希标识：cache_id=e39847930b552a19 里的十六进制会被当成"数字"，
    # 进而污染补丁内容（真实对话里踩过这个坑）。
    raw = re.sub(r"\bcache_id\s*=\s*[0-9a-fA-F]+", " ", raw)
    raw = re.sub(r"\b[0-9a-fA-F]{16,}\b", " ", raw)
    numbers: list[str] = []
    codes: list[str] = []

    # 先取编号（含字母），再从剩余文本里取纯数字，避免 "Err-08" 的 08 被算成数字
    code_spans: list[tuple[int, int]] = []
    for pat in _CODE_PATTERNS:
        for m in pat.finditer(raw):
            token = m.group(0).strip()
            if not token:
                continue
            # 过滤掉 "T 645" 这类被正则切碎的片段：必须含数字
            if not any(ch.isdigit() for ch in token):
                continue
            codes.append(token)
            code_spans.append((m.start(), m.end()))

    def _in_code_span(pos: int) -> bool:
        return any(start <= pos < end for start, end in code_spans)

    for m in _NUMBER_RE.finditer(raw):
        if _in_code_span(m.start()):
            continue
        numbers.append(_normalize_number(m.group(0)))

    entities = _ENTITY_RE.findall(raw)
    constraints = _clauses(raw, _CONSTRAINT_RE)
    decisions = _clauses(raw, _DECISION_RE)

    return {
        "numbers": _dedupe_keep_order(numbers),
        "codes": _dedupe_keep_order([c.upper() for c in codes]),
        "entities": _dedupe_keep_order(entities),
        "constraints": _dedupe_keep_order(constraints),
        "decisions": _dedupe_keep_order(decisions),
    }


def _canonicalize(text: str) -> str:
    """把同义词归一为组内首个词（确认/确定/选定… → 确认），便于跨说法比对。"""
    return _SYNONYM_RE.sub(lambda m: _SYNONYM_MAP[m.group(0)], text or "")


def _contains_token(haystack: str, needle: str) -> bool:
    """宽松包含：忽略大小写、空白与千分位逗号，支持同义词归一与「前缀命中」。

    - 去逗号：让 "1,000" 能匹配归一后的 "1000"；中文逗号是「，」，不会被误删。
    - 同义词归一：确认≈选定、采用≈使用、不得≈禁止，避免"换了说法"被误判为丢失。
    - 前缀命中：摘要是压缩产物，常把「确认采用 DTZ1352 型号」压成「确认采用 DTZ1352」。
      因此除双向包含外，再用 needle 的前半段做一次包含判断，避免把"多写了修饰词"
      误判为"信息丢失"。前缀长度取 max(6, len//2)，太短会假阳性。
    """
    if not needle:
        return True
    h = _canonicalize(re.sub(r"[\s,]", "", haystack or "")).lower()
    n = _canonicalize(re.sub(r"[\s,]", "", needle)).lower()
    if not n:
        return True
    if not h:
        return False  # 摘要为空：原文项不可能被保留
    if n in h or h in n:
        return True
    head = n[: max(6, len(n) // 2)]
    return len(head) >= 6 and head in h


def _content_chars(text: str) -> set[str]:
    """取参与近义比对的字符集合：先做同义词归一，再去空白 / 标点 / 数字。"""
    return {
        c
        for c in _CHAR_NOISE_RE.sub("", _canonicalize(text or "")).lower()
        if not c.isdigit()
    }


def _paraphrase_match(
    sentences: list[str], needle: str, threshold: float = PARAPHRASE_SIM_THRESHOLD
) -> bool:
    """近义匹配：原文片段的「内容字符」有多少比例出现在摘要的某一句里。

    用字符召回而不是整句相似度：摘要是压缩产物，句子长度与措辞都会变，
    整句相似度（Jaccard）会被长度差稀释；字符召回衡量的是「该说的内容说没说」。

    只用于约束 / 结论这类散文片段；数字、编号、型号不走这条路（必须逐字一致）。
    """
    if re.search(r"\d", needle):
        # 含数字的片段不做模糊匹配：数字本身就是约束 / 结论的实质，
        # 「不得使用 0.5S 级表」被写成「不得使用 1.0 级表」必须判丢。
        return False
    needle_chars = _content_chars(needle)
    if len(needle_chars) < 4:  # 太短的片段不做模糊匹配（假阳性风险高）
        return False
    for s in sentences:
        chars = _content_chars(s)
        if not chars:
            continue
        if len(needle_chars & chars) / len(needle_chars) >= threshold:
            return True
    return False


def _ratio(kept: int, total: int) -> float:
    if total <= 0:
        return 1.0  # 没有该类信息 = 无从丢失，视为满分
    return kept / total


def score_retention(
    original: str,
    summary: str,
    *,
    min_retention: float = DEFAULT_MIN_RETENTION,
    number_required: float = NUMBER_RETENTION_REQUIRED,
) -> RetentionReport:
    """计算压缩的信息保证率。

    :param original: 压缩前的原文（对话历史）
    :param summary: 压缩后的摘要
    :param min_retention: 综合保证率下限，低于则 passed=False
    :param number_required: 数字保留率下限（默认 1.0，硬门槛）
    """
    items = extract_key_items(original)
    summary_text = summary or ""
    # 摘要按句切一次，供近义匹配复用（避免每个待检项都重切一遍）
    summary_sentences = _sentences(summary_text)

    missing: dict[str, list[str]] = {}
    kept_counts: dict[str, int] = {}
    totals: dict[str, int] = {}
    paraphrase_matched: list[str] = []

    for kind, values in items.items():
        totals[kind] = len(values)
        kept: list[str] = []
        lost: list[str] = []
        for v in values:
            if _contains_token(summary_text, v):
                kept.append(v)
                continue
            # 近义层：仅约束 / 结论启用；数字、编号、型号必须逐字一致
            if kind in _PARAPHRASE_KINDS and _paraphrase_match(summary_sentences, v):
                kept.append(v)
                paraphrase_matched.append(v)
                continue
            lost.append(v)
        kept_counts[kind] = len(kept)
        if lost:
            missing[kind] = lost

    total_items = sum(totals.values())
    kept_items = sum(kept_counts.values())

    number_retention = _ratio(kept_counts.get("numbers", 0), totals.get("numbers", 0))
    code_retention = _ratio(kept_counts.get("codes", 0), totals.get("codes", 0))
    entity_retention = _ratio(kept_counts.get("entities", 0), totals.get("entities", 0))
    constraint_retention = _ratio(
        kept_counts.get("constraints", 0), totals.get("constraints", 0)
    )
    decision_retention = _ratio(kept_counts.get("decisions", 0), totals.get("decisions", 0))
    retention = _ratio(kept_items, total_items)

    # 编造检测：摘要里的数字/编号，原文没有 → 视为幻觉风险
    original_numbers = set(items["numbers"])
    original_codes = {c.upper() for c in items["codes"]}
    summary_numbers = set(extract_key_items(summary_text)["numbers"])
    summary_codes = {c.upper() for c in extract_key_items(summary_text)["codes"]}
    fabricated = sorted(
        n for n in summary_numbers - original_numbers if n not in original_codes
    )
    fabricated += sorted(c for c in summary_codes - original_codes if c not in original_numbers)
    fabrication_denominator = len(summary_numbers) + len(summary_codes)
    fabrication_rate = (
        len(fabricated) / fabrication_denominator if fabrication_denominator else 0.0
    )

    # 综合分：recall 为主，编造按 0.5 权重扣（编造比丢失更危险，但保留部分信息仍有价值）
    irs = max(0.0, retention - 0.5 * fabrication_rate)

    reasons: list[str] = []
    passed = True
    if total_items >= MIN_ITEMS_TO_SCORE:
        if number_retention < number_required:
            passed = False
            reasons.append(
                f"数字保留率 {number_retention:.2f} < 门槛 {number_required:.2f}"
            )
        if irs < min_retention:
            passed = False
            reasons.append(f"信息保证率 {irs:.2f} < 门槛 {min_retention:.2f}")
        if fabrication_rate > 0.0:
            passed = False
            reasons.append(f"摘要含编造数字 {len(fabricated)} 个")

    return RetentionReport(
        irs=irs,
        retention=retention,
        number_retention=number_retention,
        code_retention=code_retention,
        entity_retention=entity_retention,
        constraint_retention=constraint_retention,
        decision_retention=decision_retention,
        fabrication_rate=fabrication_rate,
        total_items=total_items,
        kept_items=kept_items,
        missing=missing,
        fabricated_numbers=fabricated,
        paraphrase_matched=paraphrase_matched,
        passed=passed,
        reasons=reasons,
    )


def build_missing_patch(report: RetentionReport, items: dict[str, list[str]]) -> str:
    """根据报告生成「缺失关键信息」补丁块，追加到摘要末尾。

    这是 restorable offloading 的补充：既不丢原文（归档层仍在），
    又保证模型在压缩后仍能拿到关键数字/编号。
    """
    if report.passed or not report.missing:
        return ""
    lines: list[str] = ["", "【压缩补充·不可丢失的关键信息】"]
    label = {
        "numbers": "数字/阈值",
        "codes": "编号/规约号",
        "entities": "型号",
        "constraints": "约束与否定",
        "decisions": "已确认结论",
    }
    for kind, values in report.missing.items():
        if not values:
            continue
        lines.append(f"- {label.get(kind, kind)}：" + "；".join(values[:20]))
    return "\n".join(lines)


def _pct(values: list[float], pct: float) -> float | None:
    """最近秩分位数（无依赖实现）；空列表返回 None。"""
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _mean(values: list[float]) -> float | None:
    """算术平均；空列表返回 None。"""
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def summarize_log(records) -> dict:
    """聚合 retention_log.jsonl 记录，产出压缩可观测看板口径的指标。

    可观测要点（对齐 ADK / Headroom / contextwatch 的 compaction 观测实践）：
      · compaction 次数与结果分布（ok / patched / fallback）——fallback 高说明摘要在丢信息；
      · 命中层级分布（L0~L5）——「有分级框架、没走分级」会表现为 L0/L3 占比异常；
      · IRS 均值 / 最低值，以及 strict_irs（以原始全文为基准，衡量裁剪到底丢了多少）；
      · 摘要长度均值 / P95 / 最大值 / 超上限次数——防止摘要退化成「第二份 transcript」；
      · 摘要 LLM 延迟均值 / P95 / 最大与失败次数；
      · prompt 长度锯齿：压缩前长度序列，正常应呈「爬升 → 压缩后回落」的锯齿形。
        （口径为**字符数**：token 需要分词器，此处不引入；中文按 ≈3 字符/token 换算即可）

    :param records: 日志记录的可迭代对象（每条形如 store._log_retention 写入的 dict）。
    :return: 聚合字典；无记录时各项为 0 / None。
    """
    by_action: dict[str, int] = {}
    by_level: dict[str, int] = {}
    irs_values: list[float] = []
    strict_values: list[float] = []
    summary_chars: list[float] = []
    latencies: list[float] = []
    prompt_chars: list[float] = []
    over_cap = 0
    failures = 0
    paraphrase_hits = 0
    total = 0

    for r in records or []:
        if not isinstance(r, dict):
            continue
        total += 1
        action = str(r.get("action") or "unknown")
        by_action[action] = by_action.get(action, 0) + 1
        level = str(r.get("compress_level") or "unknown")
        by_level[level] = by_level.get(level, 0) + 1
        if r.get("irs") is not None:
            irs_values.append(float(r["irs"]))
        if r.get("strict_irs") is not None:
            strict_values.append(float(r["strict_irs"]))
        if r.get("summary_chars") is not None:
            summary_chars.append(float(r["summary_chars"]))
        if r.get("latency_ms") is not None:
            latencies.append(float(r["latency_ms"]))
        if r.get("input_chars") is not None:
            prompt_chars.append(float(r["input_chars"]))
        if r.get("summary_capped"):
            over_cap += 1
        if r.get("summarizer_ok") is False:
            failures += 1
        paraphrase_hits += len(r.get("paraphrase_matched") or [])

    fallback = by_action.get("fallback", 0)
    # 锯齿：相邻两次压缩之间，输入长度回落即计一次「有效压缩」
    drops = 0
    drop_ratios: list[float] = []
    for prev, cur in zip(prompt_chars, prompt_chars[1:]):
        if prev > 0 and cur < prev:
            drops += 1
            drop_ratios.append(1 - cur / prev)

    return {
        "records": total,
        "by_action": by_action,
        "by_level": by_level,
        "fallback_rate": round(fallback / total, 4) if total else 0.0,
        "irs": {"avg": _mean(irs_values), "median": _pct(irs_values, 0.5), "min": _pct(irs_values, 0.0)},
        "strict_irs": {
            "avg": _mean(strict_values),
            "median": _pct(strict_values, 0.5),
            "min": _pct(strict_values, 0.0),
        },
        "summary_chars": {
            "avg": _mean(summary_chars),
            "p95": _pct(summary_chars, 0.95),
            "max": _pct(summary_chars, 1.0),
            "over_cap": over_cap,
        },
        "latency_ms": {
            "avg": _mean(latencies),
            "p95": _pct(latencies, 0.95),
            "max": _pct(latencies, 1.0),
        },
        "failures": failures,
        "paraphrase_matched": paraphrase_hits,
        "prompt_chars_series": [round(v) for v in prompt_chars[-200:]],
        "sawtooth": {
            "drops": drops,
            "avg_drop_ratio": round(sum(drop_ratios) / len(drop_ratios), 4)
            if drop_ratios
            else None,
        },
    }


__all__ = [
    "RetentionReport",
    "extract_key_items",
    "score_retention",
    "build_missing_patch",
    "summarize_log",
    "DEFAULT_MIN_RETENTION",
    "NUMBER_RETENTION_REQUIRED",
    "PARAPHRASE_SIM_THRESHOLD",
]
