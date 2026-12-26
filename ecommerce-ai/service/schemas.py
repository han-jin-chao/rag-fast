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


class ProductSearchQuery(BaseModel):
    """结构化商品检索：硬约束（价格 / 库存 / 资质 / 参数）先过滤，query 只影响排序。"""

    query: str = Field(default="", description="自然语言或型号关键词，可空")
    category: Optional[str] = Field(default=None, description="类目包含匹配，如「三相」")
    price_min: Optional[float] = Field(default=None, ge=0, description="价格下限（元）")
    price_max: Optional[float] = Field(default=None, ge=0, description="价格上限（元）")
    min_stock: int = Field(default=0, ge=0, description="最小库存")
    certs: list[str] = Field(default_factory=list, description="必须具备的资质，如 CMC / CPA")
    specs: dict[str, str] = Field(
        default_factory=dict, description="参数约束，如 {「准确度」: 「0.5S」}"
    )
    limit: int = Field(default=5, ge=1, le=50, description="返回条数上限")
