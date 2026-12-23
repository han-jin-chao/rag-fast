"""API 请求 / 响应模型（pydantic）。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., description="用户问题 / 任务")
    thread_id: Optional[str] = Field(default="default", description="会话 id")
    mode: Optional[str] = Field(default="fast", pattern="^(fast|deep)$")
    multi: bool = Field(default=False, description="是否使用多 Agent 协作模式")


class ProductQuery(BaseModel):
    model: str = Field(..., description="商品型号，如 DTZ1352")


class MaterialQuery(BaseModel):
    keyword: Optional[str] = Field(default="", description="检索关键词，空则列出全部")
