"""跨会话画像 / 长期事实抽取：从最近若干轮对话里提炼可复用的偏好与事实。

与 terminology 的 LLM 接入同一套降级约定：
  · 延迟 import，缺依赖 / 超时 / 熔断 / 解析失败一律返回 []，绝不抛异常；
  · 走轻量模型（make_lite_llm），单次调用成本可控；
  · 只提炼「跨会话仍成立」的信息，不抄录单次问答内容。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

# 抽取提示词：只要跨会话仍成立的偏好与事实，避免把一次性问答写进画像
_EXTRACT_PROMPT = (
    "你是记忆整理助手。从下面的对话里提炼「跨会话仍然成立」的信息，分两类：\n"
    "- profile：用户长期偏好 / 习惯 / 角色（如：偏好简洁回答、常用 0.5S 级表、负责计量检定）\n"
    "- fact：可长期复用的客观事实（如：现场表计型号 DTZ1352、通信地址 01）\n\n"
    "要求：\n"
    "1. 每条一句话，不超过 60 字，去掉寒暄与单次问答细节；\n"
    "2. 没有值得长期保留的信息就返回空列表，不要硬凑；\n"
    "3. 最多输出 6 条。\n\n"
    "【对话记录】\n{history}"
)


class _ProfileItem:
    """单条画像/事实（结构化输出用）。"""

    def __init__(self, kind: str = "", content: str = "") -> None:
        self.kind = kind
        self.content = content


def _build_model() -> Any:
    """构造结构化输出模型（延迟 import，缺 pydantic 时抛错由调用方兜住）。"""
    from pydantic import BaseModel, Field

    class _Item(BaseModel):
        kind: str = Field(description="profile 或 fact")
        content: str = Field(description="一句话内容")

    class _Items(BaseModel):
        items: list[_Item] = Field(default_factory=list)

    return _Items


def extract_profile_items(text: str, timeout_s: float = 25.0) -> list[tuple[str, str]]:
    """从对话文本里抽取画像/事实，返回 [(kind, content), ...]。

    kind ∈ {"profile", "fact"}；任何异常返回 []（绝不影响问答主流程）。
    """
    text = (text or "").strip()
    if not text:
        return []
    try:
        from ..config import MEMORY_ENHANCE
        from ..llm import make_lite_llm

        if not MEMORY_ENHANCE.get("profile_enabled", False):
            return []

        model = _build_model()
        llm = make_lite_llm(temperature=0.0, streaming=False)
        structured = llm.with_structured_output(model)

        # 超时兜底：LLM 调用放到 daemon 线程里 join，避免拖住后台任务
        result: dict[str, Any] = {}

        def _call() -> None:
            try:
                result["data"] = structured.invoke(_EXTRACT_PROMPT.format(history=text))
            except Exception as exc:  # noqa: BLE001 抽取失败不影响问答
                result["error"] = exc

        worker = threading.Thread(target=_call, daemon=True, name="profile-extract")
        worker.start()
        worker.join(timeout_s)
        if worker.is_alive() or "data" not in result:
            return []

        data = result["data"]
        raw = getattr(data, "items", None)
        if raw is None and isinstance(data, dict):
            raw = data.get("items")
        out: list[tuple[str, str]] = []
        for item in raw or []:
            kind = str(getattr(item, "kind", "") or "").strip().lower()
            content = str(getattr(item, "content", "") or "").strip()
            if kind not in ("profile", "fact") or not content:
                continue
            out.append((kind, content[:120]))
        return out
    except Exception as exc:  # noqa: BLE001 缺依赖/配置异常都降级
        logger.warning("画像抽取降级（返回空）：%s", type(exc).__name__)
        return []
