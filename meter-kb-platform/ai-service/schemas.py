"""请求体模型：pydantic 在系统边界做参数校验，非法请求直接 422。"""

from typing import Dict, List

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    thread_id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1)
    # fast: 粗召回 top5 不精排；deep: 粗召回 40 + 精排 top15
    # auto: 先粗召回，有命中直接 RAG 直答，无命中转 deep Agent（路由分流）
    mode: str = Field(default="fast", pattern="^(fast|deep|auto)$")
    # 多模态附件：由 /attachments 解析出的文本，随本轮问题一起参与检索与回答
    attachments: List[Dict[str, str]] = Field(default_factory=list)
    # 已登录用户身份：由后端 JWT 鉴权后透传，用于技能权限/审计；外部直连可空
    user_id: str = ""
    username: str = ""
    role: str = "USER"
    department: str = ""


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    mode: str = Field(default="fast", pattern="^(fast|deep)$")
    # 检索范围：content=按内容（向量+BM25 检索切块），title=按标题（文件名模糊匹配）
    scope: str = Field(default="content", pattern="^(content|title)$")


class DocumentDeleteRequest(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)


class VectorDeleteRequest(BaseModel):
    """按文件删除向量（不动 data/docs 下的物理文件）"""

    file_name: str = Field(min_length=1, max_length=255)


class QuotaAssignRequest(BaseModel):
    """管理员分配 / 调整用户 Token 配额。"""

    user_id: str = Field(min_length=1, max_length=64)
    quota: int = Field(ge=0)  # 周期内可用 token 上限，0 表示不限
    username: str = ""
    period: str = Field(default="month", pattern="^(day|month|total)$")
    status: int = Field(default=1, pattern="^(0|1)$")  # 1=启用配额限制，0=停用
