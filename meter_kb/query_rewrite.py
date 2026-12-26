"""查询改写（Query Rewriting）+ 多路改写融合（RRF）。

定位：检索前的「查询理解层」，把用户的口语化 / 多实体 / 信息不足的问题，
改写成更适合 BM25 与向量检索的多个 query 变体，再用 Reciprocal Rank Fusion
把多路检索结果融合成一份排序。

设计取舍（面试可讲）：
  · 纯标准库实现，LLM 只是可选增强（hyde 路径 try/except 调用，失败走模板），
    保证离线、容器内、无 Key 环境都能跑，且结果可复现。
  · 「精确查询保护」优先于一切改写：型号 / 错误码 / 规约号 / 十六进制报文 /
    引号精确串一旦命中，只做术语归一，绝不做扩展、分解或 HyDE —— 这类 token
    是检索的主键，改写等于自伤（Err-08 被扩写成「故障码处理」就检索不到故障码表）。
  · 5 条改写路径各司其职：normalize（术语归一）、expand（领域限定词扩展）、
    decompose（多问题拆解）、hyde（假设性答案）、synonym（同义替换）。
  · 融合用 RRF（rank-based），不需要各路的原始分数同分布，天然适配
    BM25 / 向量 / 精排混合的场景。

对外契约见各函数 docstring；模块不修改任何既有模块。
"""

from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# 常量：改写路径 / 术语词典 / 精确查询保护
# --------------------------------------------------------------------------- #
REWRITE_PATHS = ["normalize", "expand", "decompose", "hyde", "synonym"]

# 口语 → 标准术语（最长匹配优先替换，见 normalize_terms）
TERM_MAP = {
    "电表走得快": "电能表误差超差",
    "表不准": "电能表计量误差超差",
    "读数不对": "电能表示值误差",
    "连不上": "通信失败",
    "通讯不上": "通信失败",
    "离线": "终端离线",
    "跳闸": "负荷开关动作",
    "黑屏": "显示屏无显示",
    "表烧了": "电能表损坏",
    "误差大": "基本误差超差",
    "不走字": "电能表不计量",
    "偷电": "窃电",
    "抄不到": "抄表失败",
    "报错了": "故障码告警",
    "校验不过": "CRC校验失败",
}

# 精确查询保护：命中即不做扩展 / 分解 / HyDE
EXACT_PATTERNS: dict[str, re.Pattern[str]] = {
    "型号": re.compile(r"[A-Z]{2,}\d{3,}"),
    "错误码": re.compile(r"Err-?\d+", re.IGNORECASE),
    "规约号": re.compile(r"DL\s*/?\s*T\s*\d+", re.IGNORECASE),
    "十六进制报文": re.compile(r"^[0-9A-Fa-f\s]{8,}$"),
    "引号精确串": re.compile(r'"[^"]{2,30}"'),
}

_MIN_QUERY_LEN = 4

# 领域限定词表：关键词 → 该领域的检索限定词（用于 expand 路径）。
# 顺序即优先级：越专指、越少歧义的规则放越前，避免「准确度等级」被误判成误差域。
DOMAIN_HINTS: list[tuple[tuple[str, ...], str]] = [
    (("接线", "端子", "互感器", "ct", "极性", "相序", "布线"), "接线安装 端子"),
    (("采集", "抄表", "台区", "线损", "集中器", "采集器", "终端"), "采集系统 台区"),
    (("规约", "协议", "帧", "波特率", "控制码", "数据标识", "报文"), "通信协议 报文"),
    (("故障码", "报警", "告警", "err", "异常码"), "故障码 报警处理"),
    (("型号", "选型", "规格", "技术参数", "启动方式"), "选型 技术参数"),
    (("误差", "检定", "校准", "超差", "偏差"), "计量检定 误差分析"),
]
_DEFAULT_DOMAIN_HINT = "智能电能表 计量"

# 同义 / 近义替换对（用于 synonym 路径）；顺序即优先级
SYNONYM_PAIRS: list[tuple[str, str]] = [
    ("误差", "偏差"),
    ("检定", "校准"),
    ("故障", "异常"),
    ("通信", "通讯"),
    ("规约", "协议"),
    ("电表", "电能表"),
    ("原因", "因素"),
    ("处理", "解决"),
    ("步骤", "流程"),
    ("方法", "方式"),
    ("含义", "意思"),
    ("要求", "指标"),
    ("接线", "布线"),
    ("抄表", "抄读"),
    ("选择", "选用"),
]

# 数字 / 字母枚举不算「多问题」：Imax、cosφ=1 与 1、2、3、4 都是参数枚举
_ENUM_SEP_RE = re.compile(r"(?<=[0-9A-Za-z])\s*[、,，]\s*(?=[0-9A-Za-z])")
_DECOMPOSE_SPLIT_RE = re.compile(r"以及|和|与|及|、|，|,|；|;")
_DECOMPOSE_MIN_LEN = 4

_HYDE_TEMPLATE = "{q} 的答案通常包括：{hint} 定义 参数 处理步骤 注意事项"
_HYDE_LLM_PROMPT = (
    "你是电表计量领域的检索增强助手。请为下面的问题写一段「假设性答案」"
    "（hypothetical answer），要求：\n"
    "1. 只用一段话，包含该问题最可能的答案要点、领域术语、关键参数；\n"
    "2. 不要解释、不要反问、不要加前缀；\n"
    "3. 这段话会被直接拿去检索，请尽量使用知识库文档中的专业表述。\n\n"
    "【问题】{q}"
)


# --------------------------------------------------------------------------- #
# 1. 是否改写（精确查询保护）
# --------------------------------------------------------------------------- #
def should_rewrite(question: str) -> tuple[bool, str]:
    """判断是否需要改写。

    命中 EXACT_PATTERNS → (False, "精确查询保护：<模式名>")；
    长度 < 4 → (False, "过短")；否则 (True, "")。
    """
    q = (question or "").strip()
    for name, pattern in EXACT_PATTERNS.items():
        if pattern.search(q):
            return False, f"精确查询保护：{name}"
    if len(q) < _MIN_QUERY_LEN:
        return False, "过短"
    return True, ""


# --------------------------------------------------------------------------- #
# 2. 术语归一
# --------------------------------------------------------------------------- #
_TERM_KEYS = sorted(TERM_MAP, key=len, reverse=True)


def normalize_terms(question: str) -> str:
    """按 TERM_MAP 做口语→标准术语替换，最长匹配优先。"""
    q = question or ""
    for key in _TERM_KEYS:
        if key in q:
            q = q.replace(key, TERM_MAP[key])
    return q


# --------------------------------------------------------------------------- #
# 3. 扩展
# --------------------------------------------------------------------------- #
def _domain_hint(question: str) -> str:
    """取问题命中的领域限定词；未命中返回默认值。"""
    low = (question or "").lower()
    for keywords, hint in DOMAIN_HINTS:
        if any(kw in low for kw in keywords):
            return hint
    return _DEFAULT_DOMAIN_HINT


def expand_query(question: str) -> list[str]:
    """生成 2~3 个扩展版本：加领域上位词 / 加领域限定词 / 加同义上位词。"""
    q = (question or "").strip()
    if not q:
        return []
    out: list[str] = [f"{q} 智能电能表 计量"]
    hint = _domain_hint(q)
    if hint:
        out.append(f"{q} {hint}")
    hyper = q.replace("电表", "电能表")
    if hyper != q:
        out.append(hyper)
    return out[:3]


# --------------------------------------------------------------------------- #
# 4. 多实体 / 多问题拆解
# --------------------------------------------------------------------------- #
def decompose(question: str) -> list[str]:
    """按「和/与/以及/、/逗号」切分多问题；数字或字母枚举不算多问题。

    每段去空白后 ≥4 字才保留；不足 2 段返回空列表（表示无需拆解）。
    """
    q = (question or "").strip()
    if not q:
        return []
    stripped = _ENUM_SEP_RE.sub("", q)
    parts: list[str] = []
    for seg in _DECOMPOSE_SPLIT_RE.split(stripped):
        seg = seg.strip(" ，,、。？?！!；;")
        if len(re.sub(r"\s+", "", seg)) >= _DECOMPOSE_MIN_LEN:
            parts.append(seg)
    return parts if len(parts) >= 2 else []


# --------------------------------------------------------------------------- #
# 5. HyDE（假设性答案）
# --------------------------------------------------------------------------- #
def _llm_disabled() -> bool:
    """是否禁用 LLM（沿用 harness 的 HARNESS_DISABLE_LLM 约定）。"""
    flag = os.environ.get("HARNESS_DISABLE_LLM", "").strip().lower()
    return flag not in ("", "0", "false", "no")


def hyde(question: str, ctx: str | None = None) -> str:
    """生成「假设性答案」作为检索 query。

    有可用 LLM 时尝试生成（任何异常都降级模板）；否则用模板拼接：
    `<问题> 的答案通常包括：<领域关键词> 定义 参数 处理步骤 注意事项`。
    """
    q = (question or "").strip()
    if not q:
        return ""
    if ctx:
        return _HYDE_TEMPLATE.format(q=q, hint=ctx)
    if not _llm_disabled():
        try:
            from .llm import make_chat_llm

            llm = make_chat_llm(temperature=0.0, streaming=False)
            if llm is not None:
                msg = llm.invoke(
                    [("user", _HYDE_LLM_PROMPT.format(q=q))]
                )
                text = (getattr(msg, "content", "") or "").strip()
                if text:
                    return text
        except Exception:  # noqa: BLE001,S110 缺依赖 / 未配置 Key / 调用失败都走模板
            pass
    return _HYDE_TEMPLATE.format(q=q, hint=_domain_hint(q))


# --------------------------------------------------------------------------- #
# 6. 同义替换
# --------------------------------------------------------------------------- #
def synonym_expand(question: str) -> list[str]:
    """同义 / 近义替换生成 2 个变体（无可用替换时返回空列表）。"""
    q = (question or "").strip()
    if not q:
        return []
    out: list[str] = []
    for a, b in SYNONYM_PAIRS:
        if a in q:
            cand = q.replace(a, b)
            if cand != q and cand not in out:
                out.append(cand)
        if len(out) >= 2:
            break
    return out


# --------------------------------------------------------------------------- #
# 7. 改写主入口
# --------------------------------------------------------------------------- #
def _path_variants(path: str, question: str) -> list[str]:
    if path == "normalize":
        return [normalize_terms(question)]
    if path == "expand":
        return expand_query(question)
    if path == "decompose":
        return decompose(question)
    if path == "hyde":
        return [hyde(question)]
    if path == "synonym":
        return synonym_expand(question)
    return []


def rewrite(question: str, paths: list[str] | None = None) -> dict:
    """把一个问题改写成多路 query 变体。

    返回 {"original", "variants": [{"path", "query"}], "changed", "reason"}。
    不改写时 variants 只含术语归一结果；改写时按 paths 顺序生成、去重、
    过滤与 original 完全相同的变体。
    """
    q = (question or "").strip()
    order = list(paths) if paths else list(REWRITE_PATHS)

    ok, reason = should_rewrite(q)
    if not ok:
        return {
            "original": q,
            "variants": [{"path": "normalize", "query": normalize_terms(q)}],
            "changed": False,
            "reason": reason,
        }

    variants: list[dict[str, str]] = []
    seen: set[str] = set()
    for path in order:
        for cand in _path_variants(path, q):
            cand = (cand or "").strip()
            if not cand or cand == q or cand in seen:
                continue
            seen.add(cand)
            variants.append({"path": path, "query": cand})

    if not variants:  # 该问题没有可用的改写（无同义词、无多实体）→ 只保留术语归一
        variants = [{"path": "normalize", "query": normalize_terms(q)}]

    return {
        "original": q,
        "variants": variants,
        "changed": any(v["query"] != q for v in variants),
        "reason": "",
    }


# --------------------------------------------------------------------------- #
# 8. RRF 融合
# --------------------------------------------------------------------------- #
def rrf_fuse(ranked_lists: list[list[dict]], k: int = 60) -> list[dict]:
    """Reciprocal Rank Fusion：score = Σ 1/(k + rank_i)，按 score 降序。

    ranked_lists 为多路的文件级排序（每项至少含 fileName）；融合结果额外带
    `_paths`（各路原始名次与原始分数），便于解释「为什么这个文件排前面」。
    """
    scores: dict[str, float] = {}
    trace: dict[str, list[dict[str, Any]]] = {}
    for list_idx, ranked in enumerate(ranked_lists or []):
        for rank, item in enumerate(ranked or [], start=1):
            if not isinstance(item, dict):
                continue
            fname = str(item.get("fileName") or item.get("file_name") or "未知")
            scores[fname] = scores.get(fname, 0.0) + 1.0 / (k + rank)
            trace.setdefault(fname, []).append(
                {
                    "list": list_idx,
                    "rank": rank,
                    "raw_score": item.get("score"),
                }
            )
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        {"fileName": fname, "score": round(score, 6), "_paths": trace[fname]}
        for fname, score in ordered
    ]


# --------------------------------------------------------------------------- #
# 9. 多路检索 + 融合
# --------------------------------------------------------------------------- #
def _as_ranked(hits: list[dict]) -> list[dict]:
    """把各种检索返回结构统一成 [{"fileName", "score"}]。"""
    out: list[dict] = []
    for h in hits or []:
        if not isinstance(h, dict):
            continue
        out.append(
            {
                "fileName": str(h.get("fileName") or h.get("file_name") or "未知"),
                "score": float(h.get("score") or 0.0),
            }
        )
    return out


def _local_ranked(question: str, k: int) -> list[dict]:
    """本地 BM25 降级检索（无 index / 无外部向量服务时使用）。"""
    try:
        from .harness.targets import RetrievalTarget
        from .harness.types import HarnessSample

        out = RetrievalTarget(index=None, mode="fast", k=k).run(
            HarnessSample(id="_query_rewrite", question=question)
        )
        ranked = _as_ranked(out.ranked_docs)
        if ranked:
            return ranked[:k]
    except Exception:  # noqa: BLE001,S110 降级链路本身失败时继续往下试
        pass
    try:
        from .ragas_eval.runner import _local_bm25_search

        return _as_ranked(_local_bm25_search(question, k))[:k]
    except Exception:  # noqa: BLE001 重依赖缺失时返回空结果
        return []


def _retrieve_one(index: Any, question: str, k: int) -> list[dict]:
    """单路检索：优先 build_retriever，异常 / 空结果则本地 BM25 降级。"""
    try:
        from .retriever import build_retriever

        nodes = build_retriever(index, "fast").retrieve(question) or []
        from .evaluation import rank_files

        ranked = _as_ranked(rank_files(nodes))
        if ranked:
            return ranked[:k]
    except Exception:  # noqa: BLE001,S110 缺依赖 / 未配置 / index 为空都降级
        pass
    return _local_ranked(question, k)


def retrieve_multi(
    index: Any,
    question: str,
    k: int = 5,
    paths: list[str] | None = None,
    top_n: int = 5,
) -> dict:
    """多路改写检索 + RRF 融合。

    k 为每路检索深度，top_n 为融合后返回条数。返回
    {"original", "variants", "per_path", "ranked", "fusion", "k"}。
    """
    rw = rewrite(question, paths=paths)
    variants = rw["variants"]

    def _run(v: dict) -> list[dict]:
        """单路检索：异常只记日志并按空结果处理，不拖累其他路。"""
        try:
            return _retrieve_one(index, v["query"], k)
        except Exception as exc:  # noqa: BLE001 单路故障隔离，避免整条链路失败
            logger.warning("query_rewrite: 检索路径 %s 失败: %s", v["path"], exc)
            return []

    # 并发检索：N 路延迟不再线性叠加；pool.map 保证结果顺序与输入 query 顺序一致
    if variants:
        with ThreadPoolExecutor(max_workers=min(len(variants), 4)) as pool:
            results = list(pool.map(_run, variants))
    else:
        results = []

    per_path: dict[str, list[dict]] = {}
    ranked_lists: list[list[dict]] = []
    for v, docs in zip(variants, results):
        per_path.setdefault(v["path"], []).extend(
            {**d, "query": v["query"]} for d in docs
        )
        ranked_lists.append(docs)

    fused = rrf_fuse(ranked_lists)
    return {
        "original": rw["original"],
        "variants": variants,
        "per_path": per_path,
        "ranked": fused[: max(0, int(top_n))],
        "fusion": "rrf",
        "k": k,
    }
