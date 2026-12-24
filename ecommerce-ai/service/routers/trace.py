"""Agent 调用轨迹路由：模块级内存 recorder + 最近轨迹树查询。

端点（挂在 /api 前缀下，最终为 /api/trace/...）：
  · GET  /api/trace/recent   返回最近 agent 调用轨迹树（无真实数据时返回样例，sample=true）
  · POST /api/trace/record   写入一条真实轨迹（供多 Agent 运行时 / 后续接入调用）

单条轨迹结构（一次多 Agent 运行一条）：
  {
    "runId": "...", "question": "...", "startedAt": "...", "durationMs": 1234.0,
    "sample": false,
    "spans": [
      {"name": "supervisor", "children": [
        {"name": "service",  "latencyMs": 900.0, "tokens": 820},
        {"name": "review",   "latencyMs": 210.0, "ok": true},
        {"name": "finalize", "latencyMs": 60.0}
      ]}
    ]
  }
"""

from __future__ import annotations

import time
import uuid
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/trace", tags=["trace"])

# recorder 容量：只保留最近 N 条，避免内存无限增长
_MAX_RECORDS = 20

# 模块级内存 recorder（进程内，新记录插在头部）
_RECORDER: list[dict] = []


class TraceSpan(BaseModel):
    """调用树节点：name 必填，其余字段按节点类型选填。"""

    name: str
    latencyMs: Optional[float] = None
    tokens: Optional[int] = None
    ok: Optional[bool] = None
    children: list["TraceSpan"] = Field(default_factory=list)


class TraceRecord(BaseModel):
    """一次多 Agent 运行的调用轨迹。"""

    runId: str = ""
    question: str = ""
    startedAt: str = ""
    durationMs: float = 0.0
    sample: bool = False
    spans: list[TraceSpan] = Field(default_factory=list)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _sample_traces() -> list[dict]:
    """无真实数据时返回的样例轨迹（标注 sample=true），便于前端可视化演示。"""
    return [
        {
            "runId": "sample-001",
            "question": "DTZ1352 三相智能电能表的现货与报价？",
            "startedAt": "2026-12-24T10:12:03",
            "durationMs": 3820.0,
            "sample": True,
            "spans": [
                {
                    "name": "supervisor",
                    "children": [
                        {"name": "service", "latencyMs": 2410.0, "tokens": 1180},
                        {"name": "review", "latencyMs": 620.0, "ok": True},
                        {"name": "finalize", "latencyMs": 180.0},
                    ],
                }
            ],
        },
        {
            "runId": "sample-002",
            "question": "为 DTZ1352 生成一条宣传文案并做质检",
            "startedAt": "2026-12-24T09:48:51",
            "durationMs": 6120.0,
            "sample": True,
            "spans": [
                {
                    "name": "supervisor",
                    "children": [
                        {"name": "material", "latencyMs": 2980.0, "tokens": 1640},
                        {"name": "review", "latencyMs": 710.0, "ok": False},
                        {"name": "revise", "latencyMs": 1520.0, "tokens": 900},
                        {"name": "review", "latencyMs": 540.0, "ok": True},
                        {"name": "finalize", "latencyMs": 210.0},
                    ],
                }
            ],
        },
    ]


@router.get("/recent")
def recent_traces() -> list[dict]:
    """返回最近 agent 调用轨迹树；无真实数据时返回 1~2 条样例（sample=true）。"""
    if _RECORDER:
        return [dict(row) for row in _RECORDER]
    return _sample_traces()


@router.post("/record")
def record_trace(rec: TraceRecord) -> dict:
    """写入一条真实轨迹（简单实现：内存追加，超容量丢弃最旧）。"""
    row = rec.model_dump()
    if not row.get("runId"):
        row["runId"] = uuid.uuid4().hex[:12]
    if not row.get("startedAt"):
        row["startedAt"] = _now()
    row["sample"] = False
    _RECORDER.insert(0, row)
    del _RECORDER[_MAX_RECORDS:]
    return {"ok": True, "runId": row["runId"], "count": len(_RECORDER)}