"""Token 用量路由：汇总（按模型 / 会话）+ Java 上报入口。

  GET  /api/usage/summary   返回进程内 token 用量汇总（byModel / bySession）
  POST /api/usage/report    供 Java 侧上报单条用量（可选）

数据由 ecom_kb.usage 采集（llm.py 的 LLM 调用回调写入），进程内内存存储。
本路由以「相对前缀 /usage」挂到 ops 路由（/api）下，最终路径为 /api/usage/...。
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ecom_kb import usage

router = APIRouter(prefix="/usage", tags=["usage"])


class UsageReport(BaseModel):
    """单条用量上报（Java 侧可选调用）。"""

    model: str = Field(default="unknown", description="模型名")
    promptTokens: int = Field(default=0, ge=0, description="输入 token 数")
    completionTokens: int = Field(default=0, ge=0, description="输出 token 数")
    session: str = Field(default="default", description="会话标识")
    scene: str = Field(default="chat", description="场景")


@router.get("/summary")
def usage_summary() -> dict:
    """返回 token 用量汇总：按模型 / 会话分组 + 总量。"""
    return usage.summary()


@router.post("/report")
def usage_report(req: UsageReport) -> dict:
    """上报一条用量记录（供 Java 侧补充上报）。"""
    row = usage.record(
        req.model, req.promptTokens, req.completionTokens, req.session, req.scene
    )
    return {"ok": True, "recorded": row}