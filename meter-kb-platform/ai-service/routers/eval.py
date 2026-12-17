"""评测接口：接收一批评测用例，返回逐条指标与聚合报告。

请求体：
  {
    "cases": [
      {"id": 1, "group": "协议类", "question": "...",
       "expectedAnswer": "...", "expectedDocs": ["DL/T645.pdf"]}
    ],
    "mode": "deep",
    "k": 5
  }
响应：{"cases": [...], "metrics": {...}}
"""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app_state import state
from meter_kb.evaluation import run_evaluation

router = APIRouter()


class EvalCaseIn(BaseModel):
    id: int | str | None = None
    group: str = "通用"
    question: str = ""
    expected_answer: str = ""
    expected_docs: list[str] = Field(default_factory=list)


class EvalRunRequest(BaseModel):
    cases: list[EvalCaseIn]
    mode: str = Field(default="deep", pattern="^(fast|deep)$")
    k: int = Field(default=5, ge=1, le=50)


@router.post("/eval/run")
def run(req: EvalRunRequest):
    if not req.cases:
        return {"cases": [], "metrics": {}}
    cases = [c.model_dump() for c in req.cases]
    return run_evaluation(state.index, cases, mode=req.mode, k=req.k)
