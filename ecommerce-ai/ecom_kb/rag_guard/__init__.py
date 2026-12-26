"""RAG 深化能力（项目B 工业品 AI 销售）：防幻觉 / 意图识别 / 术语识别 / 内容审核。

设计约束：
  · 纯标准库实现（接口层才用到 fastapi / pydantic），不引入新依赖；
  · 各子模块相互独立、可单独导入，避免连带加载重型依赖（llama-index / langgraph）；
  · LLM 仅作「可接入点」，未显式开启或调用失败时一律降级为纯规则结果，绝不抛出；
  · 开关全部用 os.environ 读，默认值写死在模块内（不改 ecom_kb/config.py）。

对外主要入口：
    from ecom_kb.rag_guard import verify_answer, guard_answer
    from ecom_kb.rag_guard import classify_intent, extract_terms, review_document
"""

from . import hallucination, intent, review, terminology
from .hallucination import guard_answer, verify_answer
from .intent import classify_intent, detect_intent_mismatch
from .review import review_document
from .terminology import apply_human_decision, extract_terms, needs_human_review

__all__ = [
    # 子模块
    "hallucination",
    "intent",
    "terminology",
    "review",
    # 公共函数
    "verify_answer",
    "guard_answer",
    "classify_intent",
    "detect_intent_mismatch",
    "extract_terms",
    "needs_human_review",
    "apply_human_decision",
    "review_document",
]