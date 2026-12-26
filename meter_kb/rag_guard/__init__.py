"""RAG 深化能力：意图识别 / 术语识别+人工确认 / 防幻觉校验 / 内容审核。

设计约束：
  · 纯标准库实现，不引入新依赖；
  · 所有 LLM 调用（intent 兜底分类）均 try/except 降级为规则结果；
  · 各模块可独立导入，互不依赖，避免连带加载重型依赖。

对外主要入口：
    from meter_kb.rag_guard.intent import classify_intent, detect_intent_mismatch, rewrite_query
    from meter_kb.rag_guard.terminology import extract_terms, needs_human_review
    from meter_kb.rag_guard.hallucination import verify_answer, guard_answer
    from meter_kb.rag_guard.review import review_document, review_corpus, build_quality_report
"""

from . import hallucination, intent, review, terminology

__all__ = ["intent", "terminology", "hallucination", "review"]
