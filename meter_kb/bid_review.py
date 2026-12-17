"""投标文件 / 技术规范书合规审核：提取要求 → 检索知识库依据 → 输出逐条核查报告。"""

from __future__ import annotations

from .config import (
    BID_REVIEW_DOC_CHARS,
    BID_REVIEW_KB_CHARS,
    BID_REVIEW_SYSTEM_PROMPT,
)
from .domain import DOMAIN_KEYWORDS
from .llm import make_chat_llm
from .retriever import format_retrieved_nodes
from .skills import registry as skill_registry

_BID_KEYWORDS = (
    "投标",
    "招标",
    "技术规范书",
    "规范书",
    "标书",
    "应答",
    "偏离表",
    "技术协议",
    "采购技术",
)
_REVIEW_VERBS = ("审核", "审查", "核查", "核对", "检查", "评审", "把关", "合规")
_DOC_NAME_KEYWORDS = ("招标", "投标", "规范书", "标书", "技术协议", "采购技术", "应答")


def is_bid_review_request(
    question: str,
    attachment_names: list[str] | None = None,
    has_document: bool = False,
) -> bool:
    """判断是否为投标/技术规范书审核请求。

    需要同时满足：有审核意图 + 涉及投标/规范书主题 + 确实提供了文档
    （上传附件或粘贴正文），避免把「投标文件审核要点有哪些」这类知识问答误判成审核。
    """
    q = (question or "").strip()
    asked_review = any(v in q for v in _REVIEW_VERBS) or "审" in q
    if not asked_review:
        return False
    by_question = any(k in q for k in _BID_KEYWORDS)
    by_name = bool(
        attachment_names
        and any(any(k in name for k in _DOC_NAME_KEYWORDS) for name in attachment_names)
    )
    if not (by_question or by_name):
        return False
    if has_document:
        return True
    # 没有附件时，只有明确指向「这份文件」且为审核口吻才进入专门流程
    return any(
        w in q for w in ("这份", "该文件", "我的", "上传", "附件", "以下", "下面")
    )


def build_kb_context(retriever, document_text: str) -> str:
    """从待审核文档里提取专业关键词，检索知识库作为审核依据片段。"""
    text = (document_text or "").lower()
    hits = [k for k in DOMAIN_KEYWORDS if k.lower() in text]
    query = " ".join(hits[:20]) if hits else "电表 技术规范 技术参数 检定 通信 协议"
    try:
        nodes = retriever.retrieve(query)
    except Exception:
        return ""
    if not nodes:
        return ""
    context = format_retrieved_nodes(nodes)
    if len(context) > BID_REVIEW_KB_CHARS:
        context = context[:BID_REVIEW_KB_CHARS] + "\n…（知识库片段过长已截断）"
    return context


def review_stream(question: str, document_text: str, kb_context: str):
    """流式生成投标/规范书审核报告文本片段。

    优先使用企业技能中心注册的 bid_review 技能（版本化提示词/限制），
    技能被停用或未加载时回退到内置提示词，保证接口不中断。
    """
    skill = skill_registry.get("bid_review")
    system_prompt = BID_REVIEW_SYSTEM_PROMPT
    doc_limit = BID_REVIEW_DOC_CHARS
    if skill is not None and skill.status == "active":
        system_prompt = skill.prompt
        doc_limit = int(skill.limits.get("max_input_chars", BID_REVIEW_DOC_CHARS))
    doc = (document_text or "").strip()
    if len(doc) > doc_limit:
        doc = (
            doc[:doc_limit]
            + f"\n…（文档共 {len(doc)} 字，过长已截断，仅审核前 {doc_limit} 字）"
        )
    parts = [f"用户请求：{question}", "", "待审核文件内容：", doc]
    if kb_context:
        parts += ["", "【知识库参考片段】", kb_context]
    parts += ["", "请按系统要求逐项核查并输出结构化审核报告。"]
    user_prompt = "\n".join(parts)

    llm = make_chat_llm(temperature=0.1, streaming=True)
    for chunk in llm.stream([("system", system_prompt), ("user", user_prompt)]):
        text = getattr(chunk, "content", "") or ""
        if text:
            yield text
