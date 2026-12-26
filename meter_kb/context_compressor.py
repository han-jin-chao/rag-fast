"""工具输出 / 上下文的结构化压缩引擎（纯标准库）。

解决问题：工具抓网页、读文件常返回一大段噪音长文本（HTML 标签、脚本、广告、
连续空行、编号噪声等），直接塞进上下文会撑爆 token 预算。本模块把「原始工具输出」
按分层策略逐级压缩到可用长度，并给出可实测的压缩比与缓存能力。

分层（严格按此顺序逐级尝试，命中即停）：
    L0_RAW        原始长度 ≤ TOOL_OUTPUT_SOFT_LIMIT，原样返回
    L1_CLEAN      正则清洗（HTML 去脚本/导航/广告；文本去空行/编号/分隔线）后 ≤ budget
    L2_STRUCTURED 结构化：标题 + 小节 + 表格预览 + 按相关性排序的前 N 段
    L3_SUMMARY    抽取式摘要：位置权重 + 词频(TF-IDF) + 标题命中，取 Top-K 句
    L4_CACHED     压缩比 < 0.5 时落盘缓存，正文只留 cache_id + 读取提示
    L5_SUBAGENT   原始长度 > SUBAGENT_THRESHOLD 时隔离早期内容：
                  消息组结构 → 折叠为「结果摘要 + cache_id 指针」（真隔离，不改写原文）；
                  非消息组结构 → 仅标记 suggest_subagent（建议子 Agent 隔离读取）

所有阈值均为具体数字常量，见文件下方常量区；压缩比保留 4 位小数。

用法::

    from meter_kb.context_compressor import compress_tool_output, compress_context

    res = compress_tool_output(html_text, tool="web_fetch", kind="html")
    print(res.level, res.ratio, res.cache_id)

    ctx = compress_context({"retrieval": docs, "tool": raw, "history": chat})
    assert ctx["within_budget"]
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

__all__ = [
    "TOOL_OUTPUT_SOFT_LIMIT",
    "TOOL_OUTPUT_HARD_LIMIT",
    "CTX_BUDGET_TOTAL",
    "CTX_SPLIT",
    "SINGLE_TOOL_BUDGET",
    "SUMMARY_TARGET",
    "SUBAGENT_THRESHOLD",
    "SUBAGENT_RETURN_LIMIT",
    "ISOLATION_DIGEST_RATIO",
    "ISOLATION_MIN_DIGEST_ROOM",
    "CACHE_DIR",
    "CompressionLevel",
    "CompressionResult",
    "strip_noise",
    "structure_text",
    "allocate_budget",
    "compress_tool_output",
    "compress_context",
    "compress_history",
    "write_cache",
    "read_cache",
    "second_pass_compress",
    "compression_report",
]


# ============================ 常量阈值 ============================
# 字符预算口径：中文 ≈ 3 字符 / token，故 24000 字符 ≈ 8k token。
TOOL_OUTPUT_SOFT_LIMIT = 4000  # 字符；单工具返回超过此值触发压缩
TOOL_OUTPUT_HARD_LIMIT = 12000  # 字符；单工具返回硬上限（超过强制截断）
CTX_BUDGET_TOTAL = 24000  # 字符；总上下文预算（≈ 8k token）
CTX_SPLIT = {"retrieval": 0.60, "tool": 0.25, "history": 0.15}  # 三部分占比
SINGLE_TOOL_BUDGET = 6000  # 字符；单工具可用上限 = min(6000, 剩余 tool 预算)
SUMMARY_TARGET = 1200  # 字符；抽取式摘要目标长度
SUBAGENT_THRESHOLD = 40000  # 字符；超过则建议子 Agent 隔离读取
SUBAGENT_RETURN_LIMIT = 800  # 字符；子 Agent 返回体上限
ISOLATION_DIGEST_RATIO = 0.25  # L5 隔离：早期结果摘要最多占预算的 1/4
ISOLATION_MIN_DIGEST_ROOM = 120  # 字符；剩余空间小于该值就不塞摘要（塞了也读不了）
CACHE_DIR = "data/tool_cache"  # 工具原文缓存目录（相对仓库根）


# ============================ 枚举与数据类 ============================
class CompressionLevel(str, Enum):
    """压缩层级：数字越小越保留原文，越大压缩越激进。"""

    L0_RAW = "L0_RAW"  # 原样
    L1_CLEAN = "L1_CLEAN"  # 正则清洗
    L2_STRUCTURED = "L2_STRUCTURED"  # 结构化（标题/小节/表格/关键段）
    L3_SUMMARY = "L3_SUMMARY"  # 抽取式摘要
    L4_CACHED = "L4_CACHED"  # 已落盘缓存，正文只留 cache_id
    L5_SUBAGENT = "L5_SUBAGENT"  # 建议子 Agent 隔离读取


@dataclass
class CompressionResult:
    """一次工具输出压缩的结果。

    字段：
      · level：命中的压缩层级（CompressionLevel）
      · text：压缩后的正文
      · budget：本次允许的字符预算
      · original_chars：原始字符数
      · compressed_chars：压缩后字符数
      · ratio：压缩比 = compressed_chars / original_chars（保留 4 位）
      · cache_id：缓存 ID（命中 L4_CACHED 时非空）
      · catalog：结构化目录（structure_text 结果，L2/L3 时非空）
      · key_paragraphs：被选中的关键段落（L2 时非空）
      · notes：附注列表（如 "suggest_subagent" / "hard_truncated" / "cached"）
    """

    level: CompressionLevel
    text: str
    budget: int
    original_chars: int
    compressed_chars: int
    ratio: float
    cache_id: str | None = None
    catalog: dict | None = None
    key_paragraphs: list | None = None
    notes: list = field(default_factory=list)

    def __post_init__(self) -> None:
        # level 兼容传入字符串；ratio 统一保留 4 位
        if not isinstance(self.level, CompressionLevel):
            self.level = CompressionLevel(self.level)
        self.ratio = round(float(self.ratio), 4)

    @property
    def within_budget(self) -> bool:
        """正文长度是否在预算内（与真实 text 长度一致，非存储字段）。"""
        return len(self.text) <= self.budget

    def to_dict(self) -> dict:
        """转成可 JSON 序列化的字典（level 取字符串值）。"""
        return {
            "level": self.level.value,
            "text": self.text,
            "budget": self.budget,
            "original_chars": self.original_chars,
            "compressed_chars": self.compressed_chars,
            "ratio": self.ratio,
            "cache_id": self.cache_id,
            "catalog": self.catalog,
            "key_paragraphs": self.key_paragraphs,
            "notes": list(self.notes),
        }


# ============================ 内部正则 ============================
# HTML 噪声
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_HTML_SCRIPT_RE = re.compile(r"<\s*script\b[^>]*>[\s\S]*?<\s*/\s*script\s*>", re.IGNORECASE)
_HTML_STYLE_RE = re.compile(r"<\s*style\b[^>]*>[\s\S]*?<\s*/\s*style\s*>", re.IGNORECASE)
_HTML_NAV_RE = re.compile(
    r"<\s*(nav|footer|aside)\b[^>]*>[\s\S]*?<\s*/\1\s*>", re.IGNORECASE
)
# 广告容器：class / id 里含 ad / advert / sponsor / banner / promo / ggad 等词（按词边界匹配，
# 避免误伤 header / loading / read 这类含 "ad" 子串的普通单词）。
_AD_ATTR_TOKEN = (
    r"(?:[\s\-_'\"])(?:ads?|adslot|adunit|advert(?:isement)?|sponsor|banner|promo|ggad|adsbygoogle)"
    r"(?:[\s\-_'\"]|$)"
)
_AD_BLOCK_RE = re.compile(
    rf"<(?P<tag>div|section|article|aside|li|span|ins|iframe|ul)\b[^>]*?{_AD_ATTR_TOKEN}[^>]*?>"
    rf"[\s\S]*?</(?P=tag)\s*>",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_ENTITY_RE = re.compile(r"&(?:nbsp|amp|lt|gt|quot|apos|#39|#x27);", re.IGNORECASE)
# 块级闭合标签 / 换行标签：转成段落分隔，避免正文被压成一整段
_HTML_BLOCK_BREAK_RE = re.compile(
    r"</\s*(?:p|div|li|tr|h[1-6]|section|article|header|td|th|ul|ol|table|blockquote)\s*>",
    re.IGNORECASE,
)
_HTML_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)

# 文本 / Markdown 噪声
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_LINE_NOISE_RE = re.compile(
    r"(?m)^[ \t]*(?:[-*+•·▪○●►▶~]+|\d{1,4}[.、)）]|[一二三四五六七八九十百]+、|[（(]\d{1,3}[)）])[ \t]+"
)
_SEP_LINE_RE = re.compile(r"(?m)^[ \t]*[-=*_~]{3,}[ \t]*$")
_INLINE_SPACE_RE = re.compile(r"[ \t]+")
_TRAIL_SPACE_RE = re.compile(r"(?m)[ \t]+$")
_WS_RUN_RE = re.compile(r"[ \t\r\f\v]+")
_WS_LINE_RE = re.compile(r" *\n *")

# 结构识别
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_PLAIN_HEADING_RE = re.compile(
    r"^\s*(?:\d{1,3}[.、)）]|[一二三四五六七八九十百]+、|[（(]\d{1,3}[)）])\s*\S.*$"
)
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|[\s:\-|]+\|\s*$")
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")

_CJK_RANGE = ("\u4e00", "\u9fff")


# ============================ 基础工具 ============================
def _unescape_entities(text: str) -> str:
    """还原常见 HTML 实体（避免引入 html 模块，保持依赖最小）。"""
    mapping = {
        "&nbsp;": " ",
        "&amp;": "&",
        "&lt;": "<",
        "&gt;": ">",
        "&quot;": '"',
        "&apos;": "'",
        "&#39;": "'",
        "&#x27;": "'",
    }

    def _repl(m: re.Match) -> str:
        return mapping.get(m.group(0).lower(), m.group(0))

    return _HTML_ENTITY_RE.sub(_repl, text)


def _tokenize(text: str) -> list[str]:
    """分词：中文按单字、英文按单词（小写），用于词频统计。"""
    tokens: list[str] = []
    buf: list[str] = []
    for ch in text or "":
        if ch.isascii() and ch.isalpha():
            buf.append(ch.lower())
        else:
            if buf:
                tokens.append("".join(buf))
                buf = []
            if _CJK_RANGE[0] <= ch <= _CJK_RANGE[1]:
                tokens.append(ch)
    if buf:
        tokens.append("".join(buf))
    return tokens


def _split_sentences(text: str) -> list[str]:
    """按句末标点 / 换行切句，去掉空白句。"""
    return [s.strip() for s in _SENT_SPLIT_RE.split(text or "") if s.strip()]


def _detect_kind(raw: str) -> str:
    """按内容猜测输入类型：html / md / text。"""
    s = raw or ""
    head = s[:4000].lower()
    if "<html" in head or "<body" in head or "<div" in head or "<p>" in head or "<br" in head:
        return "html"
    if re.search(r"(?m)^#{1,6}\s+\S", s) or s.count("|") >= 4:
        return "md"
    return "text"


def _cache_dir() -> Path:
    """缓存目录：优先 <仓库根>/data/tool_cache，推导失败回退到 cwd。"""
    try:
        root = Path(__file__).resolve().parents[1]
        return root / CACHE_DIR
    except Exception:  # noqa: BLE001 路径推导失败时回退当前工作目录
        return Path.cwd() / CACHE_DIR


# ============================ 1. 清洗 ============================
def strip_noise(raw: str, kind: str = "text") -> str:
    """清洗原始文本噪声，返回可读正文。

    kind="html"：剥离 <script>/<style>/<nav>/<footer>/<aside>/广告容器/注释，
                 再去标签、还原实体、合并空白。
    kind="text"/"md"：去掉连续空行、行首序号噪声（项目符号 / 编号）、重复分隔线，
                      合并行内空白。

    :param raw: 原始文本（None 视为空串）。
    :param kind: "html" | "md" | "text"（其它值按 text 处理）。
    """
    text = "" if raw is None else str(raw)
    if not text:
        return ""

    if kind == "html":
        text = _HTML_COMMENT_RE.sub(" ", text)
        text = _HTML_SCRIPT_RE.sub(" ", text)
        text = _HTML_STYLE_RE.sub(" ", text)
        text = _HTML_NAV_RE.sub(" ", text)
        # 广告容器可能嵌套，迭代剥离直到稳定
        prev = None
        while prev != text:
            prev = text
            text = _AD_BLOCK_RE.sub(" ", text)
        # 块级标签转段落分隔（双换行），<br> 转单换行，再剥离剩余标签
        text = _HTML_BLOCK_BREAK_RE.sub("\n\n", text)
        text = _HTML_BR_RE.sub("\n", text)
        text = _HTML_TAG_RE.sub(" ", text)
        text = _unescape_entities(text)
        text = _WS_RUN_RE.sub(" ", text)
        text = _WS_LINE_RE.sub("\n", text)
        text = re.sub(r"\n{2,}", "\n\n", text)
        return text.strip()

    # text / md
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _MULTI_BLANK_RE.sub("\n\n", text)
    text = _LINE_NOISE_RE.sub("", text)
    text = _SEP_LINE_RE.sub("", text)
    text = _INLINE_SPACE_RE.sub(" ", text)
    text = _TRAIL_SPACE_RE.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ============================ 2. 结构化 ============================
def structure_text(raw: str) -> dict:
    """把文本解析成结构化目录：标题 / 小节 / 表格 / 段落 / 统计。

    返回::

        {
          "title": str,
          "headings": [str],
          "tables": [{"rows": int, "preview": str}],
          "paragraphs": [{"idx": int, "chars": int, "text": str}],
          "stats": {"chars": int, "paragraphs": int, "tables": int},
        }

    Markdown：识别 `#` 标题、`|...|` 表格、空行分段。
    纯文本：按空行分段，识别形如 `1.` / `一、` / `（1）` 的标题行。
    """
    text = "" if raw is None else str(raw).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    title = ""
    headings: list[str] = []
    tables: list[dict] = []
    paragraphs: list[dict] = []

    buf: list[str] = []  # 当前段落累积行
    table_buf: list[str] = []  # 当前表格累积行

    def _flush_paragraph() -> None:
        if not buf:
            return
        para = "\n".join(buf).strip()
        buf.clear()
        if para:
            paragraphs.append({"idx": len(paragraphs), "chars": len(para), "text": para})

    def _flush_table() -> None:
        if not table_buf:
            return
        rows = [r for r in table_buf if not _TABLE_SEP_RE.match(r)]
        preview = " | ".join(cell.strip() for cell in rows[0].strip().strip("|").split("|")) if rows else ""
        tables.append(
            {
                "rows": len(rows),
                "preview": preview[:160],
            }
        )
        table_buf.clear()

    for line in lines:
        stripped = line.strip()
        if _TABLE_ROW_RE.match(line):
            _flush_paragraph()
            table_buf.append(line)
            continue
        _flush_table()

        if not stripped:
            _flush_paragraph()
            continue

        m = _MD_HEADING_RE.match(stripped)
        if m:
            _flush_paragraph()
            headings.append(m.group(2).strip())
            continue

        if _PLAIN_HEADING_RE.match(stripped) and len(stripped) <= 60:
            _flush_paragraph()
            headings.append(stripped)
            continue

        buf.append(stripped)

    _flush_paragraph()
    _flush_table()

    # 标题：优先 Markdown 一级标题，其次首个小节，再次首段首行
    h1 = next((h for h in headings if h), "")
    if h1:
        title = h1
    elif paragraphs:
        title = paragraphs[0]["text"].split("\n")[0][:60]

    return {
        "title": title,
        "headings": headings,
        "tables": tables,
        "paragraphs": paragraphs,
        "stats": {
            "chars": len(text),
            "paragraphs": len(paragraphs),
            "tables": len(tables),
        },
    }


# ============================ 3. 预算分配 ============================
def allocate_budget(total: int | None = None, parts: dict[str, str] | None = None) -> dict:
    """按 CTX_SPLIT 把总预算拆成 retrieval / tool / history，并给出单工具上限。

    :param total: 总预算字符数，缺省用 CTX_BUDGET_TOTAL。
    :param parts: 可选上下文分片（键 retrieval/tool/history）；当前仅按比例分配，
                  保留该参数以兼容调用方。
    :return: {"total", "retrieval", "tool", "history", "per_tool"}；
             per_tool = min(SINGLE_TOOL_BUDGET, tool)。
    """
    total = int(total) if total is not None else CTX_BUDGET_TOTAL
    if total < 0:
        total = 0
    retrieval = int(total * CTX_SPLIT["retrieval"])
    tool = int(total * CTX_SPLIT["tool"])
    history = int(total * CTX_SPLIT["history"])
    return {
        "total": total,
        "retrieval": retrieval,
        "tool": tool,
        "history": history,
        "per_tool": min(SINGLE_TOOL_BUDGET, tool),
    }


# ============================ 打分 / 渲染（L2 / L3 内部用） ============================
def _score_paragraphs(struct: dict) -> list[tuple[int, float, str]]:
    """给段落打分并降序返回 [(idx, score, text)]。

    得分 = 0.5 * 词频(TF-IDF 密度) + 0.3 * 位置权重 + 0.2 * 标题命中。
    位置越靠前权重越高；含稀有词越多得分越高；与标题词重叠越多得分越高。
    """
    paras = struct.get("paragraphs") or []
    n = len(paras)
    if n == 0:
        return []

    toks = [_tokenize(p["text"]) for p in paras]
    df: Counter = Counter()
    for ts in toks:
        for t in set(ts):
            df[t] += 1
    idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}

    head_tokens = set(_tokenize(" ".join(struct.get("headings") or [])))
    scored: list[tuple[int, float, str]] = []
    for i, p in enumerate(paras):
        ts = toks[i]
        if not ts:
            scored.append((p["idx"], 0.0, p["text"]))
            continue
        tf = Counter(ts)
        tf_score = sum(idf.get(t, 0.0) * c for t, c in tf.items()) / len(ts)
        pos_score = 1.0 / (1.0 + i)
        uniq = set(ts)
        head_score = len(uniq & head_tokens) / len(uniq) if head_tokens else 0.0
        score = 0.5 * tf_score + 0.3 * pos_score + 0.2 * head_score
        scored.append((p["idx"], score, p["text"]))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored


def _render_structured(struct: dict, budget: int) -> tuple[str, list[dict]]:
    """把结构化目录渲染成 L2 文本：标题 + 小节 + 表格预览 + 前 N 段。

    :return: (文本, 被选中的关键段落列表)
    """
    lines: list[str] = []
    title = struct.get("title") or ""
    if title:
        lines.append(f"标题：{title}")
    headings = struct.get("headings") or []
    if headings:
        lines.append("小节：" + " / ".join(headings[:12]))
    for i, t in enumerate((struct.get("tables") or [])[:5], 1):
        lines.append(f"表格{i}（{t.get('rows', 0)} 行）：{t.get('preview', '')}")
    header = "\n".join(lines)

    selected: list[dict] = []
    body: list[str] = []
    sep = "\n段落：\n"
    used = len(header) + len(sep)  # 预留段落分隔符长度，保证拼接后不超预算
    budget = max(0, int(budget))
    for idx, score, text in _score_paragraphs(struct):
        cost = len(text) + 3  # "· " 前缀 2 字符 + join 换行 1 字符
        if used + cost > budget:
            continue
        selected.append({"idx": idx, "score": round(score, 4), "chars": len(text), "text": text})
        body.append("· " + text.replace("\n", " "))
        used += cost

    text_out = header
    if body:
        text_out = (header + sep if header else "段落：\n") + "\n".join(body)
    return text_out, selected


def _extractive_summary(struct: dict, target: int) -> str:
    """抽取式摘要：按句子打分取 Top-K，拼到 target 字符以内（保持原顺序）。"""
    paras = struct.get("paragraphs") or []
    target = max(1, int(target))
    if not paras:
        return ""

    p_score = {idx: s for idx, s, _ in _score_paragraphs(struct)}

    sents: list[dict] = []
    for p in paras:
        for s in _split_sentences(p["text"]):
            sents.append({"pos": len(sents), "idx": p["idx"], "text": s, "p": p_score.get(p["idx"], 0.0)})
    if not sents:
        return ""

    # 句子级词频（TF-IDF 密度）
    s_toks = [_tokenize(s["text"]) for s in sents]
    df: Counter = Counter()
    for ts in s_toks:
        for t in set(ts):
            df[t] += 1
    idf = {t: math.log((len(sents) + 1) / (c + 1)) + 1.0 for t, c in df.items()}

    for i, s in enumerate(sents):
        ts = s_toks[i]
        if ts:
            tf = Counter(ts)
            tf_score = sum(idf.get(t, 0.0) * c for t, c in tf.items()) / len(ts)
        else:
            tf_score = 0.0
        pos_score = 1.0 - (i / max(1, len(sents) - 1))
        s["score"] = 0.4 * s["p"] + 0.3 * tf_score + 0.3 * pos_score

    chosen: list[dict] = []
    used = 0
    for s in sorted(sents, key=lambda x: (-x["score"], x["pos"])):
        if chosen and used + len(s["text"]) > target:
            break
        if used + len(s["text"]) > target:
            continue
        chosen.append(s)
        used += len(s["text"])

    chosen.sort(key=lambda x: x["pos"])
    return "".join(s["text"] for s in chosen)[:target]


# ============================ 4. 工具输出压缩 ============================
def compress_tool_output(
    raw: str,
    *,
    tool: str = "",
    kind: str | None = None,
    budget: int | None = None,
    allow_cache: bool = True,
    allow_subagent: bool = True,
) -> CompressionResult:
    """把单条工具输出按 L0→L1→L2→L3 分层压缩到 budget 以内。

    决策顺序（严格）：
      1. 原始 ≤ TOOL_OUTPUT_SOFT_LIMIT → L0_RAW（原样）；
      2. L1 清洗后 ≤ budget → L1_CLEAN；
      3. L2 结构化（标题 + 小节 + 表格预览 + 前 N 段）≤ budget → L2_STRUCTURED；
      4. L3 抽取式摘要（≤ SUMMARY_TARGET）→ L3_SUMMARY；
      5. 原始 > SUBAGENT_THRESHOLD 且 allow_subagent → notes 追加 "suggest_subagent"；
      6. allow_cache 且压缩比 < 0.5 → 落盘缓存，level 升为 L4_CACHED，正文附读取提示；
      7. 最终仍 > TOOL_OUTPUT_HARD_LIMIT → 硬截断并记 note "hard_truncated"。

    :param raw: 原始工具输出。
    :param tool: 工具名（用于缓存命名与日志）。
    :param kind: "html"/"md"/"text"；None 时自动识别。
    :param budget: 字符预算；None 时用 SINGLE_TOOL_BUDGET。
    :param allow_cache: 是否允许落盘缓存。
    :param allow_subagent: 是否允许给出子 Agent 建议。
    """
    raw = "" if raw is None else str(raw)
    original = len(raw)
    budget = int(budget) if budget is not None else SINGLE_TOOL_BUDGET
    if budget < 0:
        budget = 0
    if kind is None:
        kind = _detect_kind(raw)

    def _make(level: CompressionLevel, text: str, **kw) -> CompressionResult:
        return CompressionResult(
            level=level,
            text=text,
            budget=budget,
            original_chars=original,
            compressed_chars=len(text),
            ratio=(len(text) / original) if original else 0.0,
            **kw,
        )

    # L0 原始（必须同时满足软上限与预算，否则小预算下预算形同虚设）
    if original <= TOOL_OUTPUT_SOFT_LIMIT and original <= budget:
        result = _make(CompressionLevel.L0_RAW, raw)
    else:
        # L1 清洗
        cleaned = strip_noise(raw, kind=kind)
        if len(cleaned) <= budget:
            result = _make(CompressionLevel.L1_CLEAN, cleaned)
        else:
            # L2 结构化
            struct = structure_text(cleaned)
            structured_text, key_paras = _render_structured(struct, budget)
            if len(structured_text) <= budget:
                result = _make(
                    CompressionLevel.L2_STRUCTURED,
                    structured_text,
                    catalog=struct,
                    key_paragraphs=key_paras,
                )
            else:
                # L3 抽取式摘要
                target = min(SUMMARY_TARGET, budget) if budget > 0 else SUMMARY_TARGET
                summary = _extractive_summary(struct, target)
                result = _make(
                    CompressionLevel.L3_SUMMARY,
                    summary,
                    catalog=struct,
                )

    # L5 子 Agent 建议（仅标记，不改层级）
    if allow_subagent and original > SUBAGENT_THRESHOLD:
        result.notes.append("suggest_subagent")

    # L4 缓存（压缩比 < 0.5）
    if (
        allow_cache
        and original > 0
        and result.level is not CompressionLevel.L0_RAW
        and result.ratio < 0.5
    ):
        info = write_cache(raw, tool=tool)
        result.cache_id = info["cache_id"]
        result.level = CompressionLevel.L4_CACHED
        result.notes.append("cached")
        result.text = (
            result.text
            + f"\n\n[cache_id: {info['cache_id']}]\n"
            + f"可用 read_cache(\"{info['cache_id']}\") 读取全文。"
        )

    # 硬上限兜底
    if len(result.text) > TOOL_OUTPUT_HARD_LIMIT:
        result.text = result.text[:TOOL_OUTPUT_HARD_LIMIT]
        if "hard_truncated" not in result.notes:
            result.notes.append("hard_truncated")

    # 预算收口：任意 budget >= 0 都保证 len(text) <= budget（budget==0 → 空串）
    if len(result.text) > budget:
        result.text = result.text[:budget]

    # 重算压缩后长度与压缩比（正文可能被追加缓存提示 / 截断）
    result.compressed_chars = len(result.text)
    result.ratio = round(result.compressed_chars / original, 4) if original else 0.0
    return result


# ============================ 5. 上下文整体压缩 ============================
def _compress_retrieval(text: str, budget: int) -> CompressionResult:
    """压缩检索片段：优先保留段落结构（L2），必要时退到摘要。"""
    return compress_tool_output(
        text,
        tool="retrieval",
        kind=_detect_kind(text),
        budget=budget,
        allow_cache=False,
        allow_subagent=False,
    )


# 对话消息的角色前缀（human:/ai:/user:...），用于判断文本是否为消息组结构
_ROLE_PREFIX_RE = re.compile(r"^\s*(?:human|ai|user|assistant|system|tool)\s*[:：]", re.I)

# L5 隔离时早期结果摘要的前缀（计入预算）
_DIGEST_PREFIX = "早期结果摘要："


def _history_groups(text: str) -> list[str]:
    """把对话历史切成「消息组」：一行一条消息，空行不算组。

    规范依据（Microsoft Agent Framework compaction）：压缩时必须**按完整消息组选择**，
    不能为了塞进预算把一条消息切成两半；若没有任何完整组能放下，则跳过压缩、保留原历史。
    """
    return [line for line in (text or "").split("\n") if line.strip()]


def _keep_recent_groups(groups: list[str], budget: int) -> tuple[str, int]:
    """从最近往前累加完整消息组，直到预算用尽。

    :return: (拼接后的文本, 保留的组数)；放不下任何一组时返回 ("", 0)
    """
    kept: list[str] = []
    total = 0
    for line in reversed(groups):
        cost = len(line) + 1  # +1 为换行
        if total + cost > budget:
            break
        kept.append(line)
        total += cost
    if not kept:
        return "", 0
    return "\n".join(reversed(kept)), len(kept)


def _isolate_early_groups(
    text: str, cleaned: str, budget: int, *, allow_cache: bool = True
) -> CompressionResult | None:
    """L5 真隔离：把早期消息组折叠成「结果摘要 + 确定性指针」，只保留最近轮次原文。

    规范依据：
      · Spine（arxiv 2610.37224）：已完成子任务的**细节用其提交结果替换**——
        保留结果、丢弃过程细节，而不是整段丢弃。
      · Context Bookmarking（arxiv 2612.12493）：渐进级联压缩 + **确定性指针**，
        单次 load 即可恢复，指针必须写在正文里且不被截断。

    与 L2 的区别：L2 只丢早期轮次并留 cache_id；L5 额外把早期轮次**归纳成一段
    结果摘要**留在正文，使模型即使不回取也有"结果"可用。

    :return: 命中时返回 CompressionResult；非消息组结构或连一条都放不下时返回 None
             （交给 L2 / L3 处理，避免把长散文误当消息组）。
    """
    groups = _history_groups(cleaned)
    if not groups or not any(_ROLE_PREFIX_RE.match(g) for g in groups):
        return None

    header = "[已隔离早期消息：细节折叠为结果摘要，原文可回取]"
    pointer = "原文已归档，可调用 read_cache 分页回取。"
    cache_id: str | None = None
    if allow_cache:
        try:
            cache = write_cache(text, tool="history")
            cache_id = cache.get("cache_id")
        except Exception:  # noqa: BLE001 缓存失败退化为「归档层可回取」
            cache_id = None
    if cache_id:
        pointer = f"原文已缓存 cache_id={cache_id}，可调用 read_cache 分页回取。"

    fixed = len(header) + len(pointer) + 3  # 3 = 三处换行
    # 为「早期结果摘要」预留固定空间（占可用预算的 1/4，上限 SUBAGENT_RETURN_LIMIT）。
    # 若预留后连一条最近消息都放不下，则退回 target=0（只保留最近轮次，退化为 L2 语义）。
    avail = max(0, budget - fixed)
    digest_target = min(int(avail * ISOLATION_DIGEST_RATIO), SUBAGENT_RETURN_LIMIT)
    if digest_target < ISOLATION_MIN_DIGEST_ROOM:  # 空间太小，摘要没有信息量，不如不塞
        digest_target = 0
    recent_text, kept = "", 0
    for target in (digest_target, 0):
        recent_text, kept = _keep_recent_groups(
            groups, max(0, avail - target - (len(_DIGEST_PREFIX) if target else 0))
        )
        if kept:
            break
    if not kept:
        return None
    early = groups[: len(groups) - kept]

    digest = ""
    if target and early:
        digest = _extractive_summary(structure_text("\n".join(early)), target)

    parts = [header]
    if digest:
        parts.append(_DIGEST_PREFIX + " ".join(digest.split("\n")))
    parts.append(pointer)
    parts.append(recent_text)
    body = "\n".join(parts)
    notes = ["suggest_subagent", f"isolated_early_groups={len(early)}/{len(groups)}"]
    if cache_id:
        notes.append("archived_pointer")

    return CompressionResult(
        level=CompressionLevel.L5_SUBAGENT,
        text=body,
        budget=budget,
        original_chars=len(text),
        compressed_chars=len(body),
        ratio=(len(body) / len(text)) if text else 0.0,
        cache_id=cache_id,
        notes=notes,
    )


def _compress_history(text: str, budget: int, *, allow_cache: bool = True) -> CompressionResult:
    """压缩历史对话：走完整的 L0→L1→L2→L3→L4→L5 决策链。

    与 `compress_tool_output` 同一套顺序，但 L2 的语义换成「按完整消息组保留最近轮次」
    ——对话历史没有 Markdown 标题结构，按段落渲染会丢掉轮次边界，必须按行分组。

    决策顺序：
      1. 原文 ≤ budget → L0_RAW（不动）
      2. L1 清洗（去空行/分隔线/控制字符）后 ≤ budget → L1_CLEAN
      3. L2 结构化：按完整消息组保留最近轮次，≤ budget → L2_STRUCTURED
         · 若一组都放不下 → 跳过（返回 L0，保持原文），符合「放不下就不压」的规范
      4. L3 抽取式摘要（目标 ≤ min(budget, SUMMARY_TARGET)）→ L3_SUMMARY
      5. L3 后压缩比 < 0.5 且 allow_cache → 原文落盘，正文附 cache_id 提示 → L4_CACHED
      6. 原文 > SUBAGENT_THRESHOLD 且是消息组结构 → L5 真隔离：早期消息折叠成
         「结果摘要 + cache_id 指针」（Spine + Context Bookmarking），层级升 L5_SUBAGENT；
         非消息组结构（纯散文）则只追加 suggest_subagent 建议
      7. 最终仍 > budget → 硬截断并记 hard_truncated（L5 截断）
    """
    text = "" if text is None else str(text)
    original = len(text)
    budget = max(0, int(budget))

    def _make(level: CompressionLevel, body: str, **kw) -> CompressionResult:
        return CompressionResult(
            level=level,
            text=body,
            budget=budget,
            original_chars=original,
            compressed_chars=len(body),
            ratio=(len(body) / original) if original else 0.0,
            **kw,
        )

    # L0 原样
    if original <= budget:
        return _make(CompressionLevel.L0_RAW, text)

    # L1 清洗
    cleaned = strip_noise(text, kind="text")
    if len(cleaned) <= budget:
        return _make(CompressionLevel.L1_CLEAN, cleaned)

    # L5 真隔离：超长历史（> SUBAGENT_THRESHOLD）且是消息组结构时，
    # 早期消息折叠成「结果摘要 + 指针」，不再只是打一个 suggest_subagent 标记。
    if original > SUBAGENT_THRESHOLD:
        isolated = _isolate_early_groups(text, cleaned, budget, allow_cache=allow_cache)
        if isolated is not None:
            return isolated

    # L2 按完整消息组保留最近轮次
    groups = _history_groups(cleaned)
    kept_text, kept_groups = _keep_recent_groups(groups, budget)
    if kept_text:
        dropped = len(groups) - kept_groups
        notes = [f"kept_recent_groups={kept_groups}/{len(groups)}"]
        result = _make(CompressionLevel.L2_STRUCTURED, kept_text, notes=notes)
        # restorable offloading：被裁掉的早期轮次必须落盘可回取，
        # 否则"裁剪"就等价于"永久丢失"，与 IRS 的保真要求直接冲突。
        if dropped > 0 and allow_cache:
            try:
                cache = write_cache(text, tool="history")
                cache_id = cache.get("cache_id")
                if cache_id:
                    body = (
                        f"{kept_text}\n\n[早期 {dropped} 条消息已归档] "
                        f"cache_id={cache_id}，可调用 read_cache 回取。"
                    )
                    result = _make(
                        CompressionLevel.L2_STRUCTURED,
                        body,
                        cache_id=cache_id,
                        notes=notes + ["archived_dropped"],
                    )
            except Exception:  # noqa: BLE001 缓存失败不影响压缩
                pass
        return result
    # 只有「确实是对话消息结构」且一组都放不下时，才按规范跳过（保留原文）。
    # 纯散文 / 单行长文本没有 role 前缀，不属于消息组，应继续走 L3 摘要，
    # 否则超长散文会被误判为「放不下」而永远压缩不动。
    if groups and all(_ROLE_PREFIX_RE.match(g) for g in groups):
        return _make(
            CompressionLevel.L0_RAW,
            text,
            notes=["skipped_no_group_fits"],
        )

    # L3 抽取式摘要
    struct = structure_text(cleaned)
    target = min(budget, SUMMARY_TARGET) if budget > 0 else SUMMARY_TARGET
    summary = _extractive_summary(struct, target)
    result = _make(CompressionLevel.L3_SUMMARY, summary)

    # L4 落盘缓存：压缩比 < 0.5 才值得缓存（否则缓存开销不划算）
    if allow_cache and result.ratio < 0.5 and original > 0:
        try:
            cache = write_cache(text, tool="history")
            cache_id = cache.get("cache_id")
            if cache_id:
                body = (
                    f"{summary}\n\n[原文已缓存] cache_id={cache_id}，"
                    f"可调用 read_cache 分页回取完整历史。"
                )
                result = _make(
                    CompressionLevel.L4_CACHED, body, cache_id=cache_id, notes=["cached"]
                )
        except Exception:  # noqa: BLE001 缓存失败不影响压缩
            pass

    # L5 子 Agent 建议 + 硬截断
    notes = list(result.notes)
    if original > SUBAGENT_THRESHOLD:
        notes.append("suggest_subagent")
    body = result.text
    if len(body) > budget:
        # 截断时必须保住「原文可回取」的提示：它是 restorable offloading 的入口，
        # 被切掉模型就不知道还能 read_cache，等于把可恢复变成了真丢失。
        tail = ""
        if result.cache_id:
            tail = (
                f"\n\n[原文已缓存] cache_id={result.cache_id}，"
                f"可调用 read_cache 分页回取完整历史。"
            )
        room = max(0, budget - len(tail))
        body = body[:room] + tail
        notes.append("hard_truncated")
    if notes != result.notes:
        result = _make(result.level, body, cache_id=result.cache_id, notes=notes)
    return result


def compress_history(text: str, budget: int | None = None, *, allow_cache: bool = True) -> dict:
    """对外暴露的「历史对话分级压缩」入口（走 L0~L5 完整链路）。

    供记忆整理层（MemoryStore._do_compact）在调用 LLM 摘要之前做预压缩：
    先用确定性规则把历史压到预算内（L0~L2），再把压缩结果交给 LLM 做语义摘要（L3 语义层）。

    :return: {"level": str, "text": str, "ratio": float, "original_chars": int,
              "compressed_chars": int, "notes": [...], "cache_id": str|None}
    """
    text = "" if text is None else str(text)
    if budget is None:
        # 规范：摘要预算 = 原文 20%，下限 2000 字符（Hermes Agent _SUMMARY_RATIO）
        budget = max(2000, int(len(text) * 0.20))
    result = _compress_history(text, budget, allow_cache=allow_cache)
    return {
        "level": result.level.value,
        "text": result.text,
        "ratio": result.ratio,
        "original_chars": result.original_chars,
        "compressed_chars": result.compressed_chars,
        "notes": list(result.notes),
        "cache_id": result.cache_id,
    }


def compress_context(parts: dict[str, str], total_budget: int | None = None) -> dict:
    """按 retrieval / tool / history 三部分分别压缩整段上下文。

    :param parts: 上下文分片，键 retrieval / tool / history（缺省当空串）。
    :param total_budget: 总预算字符数；None 时用 CTX_BUDGET_TOTAL。
    :return: {"budget": {...}, "texts": {...}, "stats": {...},
              "total_chars": int, "within_budget": bool}
    """
    parts = parts or {}
    budget = allocate_budget(total_budget, parts)

    retrieval_text = parts.get("retrieval", "") or ""
    tool_text = parts.get("tool", "") or ""
    history_text = parts.get("history", "") or ""

    r_res = _compress_retrieval(retrieval_text, budget["retrieval"])
    t_res = compress_tool_output(
        tool_text,
        tool="tool",
        kind=_detect_kind(tool_text),
        budget=budget["per_tool"],
        allow_cache=False,
        allow_subagent=False,
    )
    h_res = _compress_history(history_text, budget["history"])

    texts = {
        "retrieval": r_res.text,
        "tool": t_res.text,
        "history": h_res.text,
    }
    stats = {
        "retrieval": {
            "level": r_res.level.value,
            "original_chars": r_res.original_chars,
            "compressed_chars": r_res.compressed_chars,
            "ratio": r_res.ratio,
        },
        "tool": {
            "level": t_res.level.value,
            "original_chars": t_res.original_chars,
            "compressed_chars": t_res.compressed_chars,
            "ratio": t_res.ratio,
        },
        "history": {
            "level": h_res.level.value,
            "original_chars": h_res.original_chars,
            "compressed_chars": h_res.compressed_chars,
            "ratio": h_res.ratio,
        },
    }
    total_chars = sum(len(t) for t in texts.values())
    return {
        "budget": budget,
        "texts": texts,
        "stats": stats,
        "total_chars": total_chars,
        "within_budget": total_chars <= budget["total"],
    }


# ============================ 6. 缓存读写 ============================
def write_cache(raw: str, tool: str = "") -> dict:
    """把原始工具输出落盘缓存（sha256 命名），返回缓存元信息。

    :return: {"cache_id": sha256(raw)[:16], "path": str, "bytes": int, "sha256": full}
    """
    raw = "" if raw is None else str(raw)
    data = raw.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    cache_id = digest[:16]
    base = _cache_dir()
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{cache_id}.txt"
    path.write_bytes(data)
    return {
        "cache_id": cache_id,
        "path": str(path),
        "bytes": len(data),
        "sha256": digest,
    }


def read_cache(cache_id: str, offset: int = 0, limit: int = 800) -> str:
    """按 offset / limit 从缓存读取文本；找不到返回空串。

    :param cache_id: 缓存 ID（write_cache 返回）。
    :param offset: 起始字符偏移（从 0 计）。
    :param limit: 读取字符数；None 或负数表示读到结尾。
    """
    if not cache_id:
        return ""
    path = _cache_dir() / f"{cache_id}.txt"
    if not path.exists():
        return ""
    text = path.read_bytes().decode("utf-8", "ignore")
    offset = max(0, int(offset))
    if limit is None or int(limit) < 0:
        return text[offset:]
    return text[offset : offset + int(limit)]


# ============================ 7. 子 Agent 返回体二次压缩 ============================
def second_pass_compress(text: str, limit: int = SUBAGENT_RETURN_LIMIT) -> str:
    """子 Agent 返回体的二次压缩：超长则抽取式压缩到 limit 内，保留首尾与关键句。

    :param text: 子 Agent 返回文本。
    :param limit: 目标字符上限。
    """
    text = "" if text is None else str(text)
    limit = max(1, int(limit))
    if len(text) <= limit:
        return text

    head_len = limit // 5
    tail_len = limit // 5
    head = text[:head_len]
    tail = text[-tail_len:]
    marker = "\n…\n"

    mid_budget = limit - len(head) - len(tail) - 2 * len(marker)
    if mid_budget < 0:
        mid_budget = 0

    struct = structure_text(strip_noise(text, kind="text"))
    key = _extractive_summary(struct, mid_budget) if mid_budget > 0 else ""

    result = head + marker + key + marker + tail
    if len(result) > limit:
        result = result[:limit]
    return result


# ============================ 8. Markdown 报告 ============================
def compression_report(raw: str, **kwargs) -> str:
    """生成压缩过程 Markdown 报告：原始长度 / 各层长度 / 压缩比 / 命中层级 / 缓存 ID。

    :param raw: 原始工具输出。
    :param kwargs: 透传给 compress_tool_output（tool / kind / budget / allow_cache / allow_subagent）。
    """
    raw = "" if raw is None else str(raw)
    original = len(raw)
    kind = kwargs.get("kind") or _detect_kind(raw)
    budget = kwargs.get("budget")
    budget = int(budget) if budget is not None else SINGLE_TOOL_BUDGET

    cleaned = strip_noise(raw, kind=kind)
    struct = structure_text(cleaned)
    structured_text, _ = _render_structured(struct, budget)
    target = min(SUMMARY_TARGET, budget) if budget > 0 else SUMMARY_TARGET
    summary = _extractive_summary(struct, target)

    res = compress_tool_output(raw, **kwargs)

    def _ratio(n: int) -> str:
        return f"{(n / original):.4f}" if original else "0.0000"

    lines = [
        "## 工具输出压缩报告",
        "",
        f"- 工具：`{kwargs.get('tool') or '-'} `；类型：`{kind}`；预算：{budget} 字符",
        f"- 原始长度：{original} 字符",
        "",
        "| 层级 | 处理后字符数 | 相对原始压缩比 |",
        "| --- | --- | --- |",
        f"| L0_RAW（原始） | {original} | {_ratio(original)} |",
        f"| L1_CLEAN（清洗） | {len(cleaned)} | {_ratio(len(cleaned))} |",
        f"| L2_STRUCTURED（结构化） | {len(structured_text)} | {_ratio(len(structured_text))} |",
        f"| L3_SUMMARY（摘要） | {len(summary)} | {_ratio(len(summary))} |",
        f"| **命中层级** | **{res.level.value}** | **{res.ratio:.4f}** |",
        "",
        f"- 命中层级：`{res.level.value}`",
        f"- 压缩后字符数：{res.compressed_chars}",
        f"- 压缩比：{res.ratio:.4f}",
        f"- 缓存 ID：`{res.cache_id}`" if res.cache_id else "- 缓存 ID：无",
        f"- 附注：{', '.join(res.notes) if res.notes else '无'}",
    ]
    return "\n".join(lines)
