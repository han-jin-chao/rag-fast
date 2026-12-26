"""技能路由（项目B）：技能列表 / 详情 / 启停 / 审计。

  GET  /skills/                 技能列表（含启停状态与校验和）
  GET  /skills/audit            审计：最近运行记录 + 聚合统计
  GET  /skills/{skill_id}       技能详情（含提示词正文与运行统计）
  POST /skills/{skill_id}/status  启用 / 停用技能（写接口，需内部令牌）
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.skills import SkillRegistry

from ..security import require_internal

router = APIRouter(prefix="/skills", tags=["skills"])

# 进程内共享：扫描内置技能目录，启停覆盖落 data/skills
_registry = SkillRegistry()


class StatusIn(BaseModel):
    status: str = Field(pattern="^(active|disabled)$", description="active 或 disabled")


@router.get("/")
def list_skills() -> dict:
    """列出全部技能（不含提示词正文）。"""
    items = _registry.list()
    return {"count": len(items), "skills": [spec.public_dict() for spec in items]}


@router.get("/audit")
def audit(limit: int = 50, skill_id: str | None = None) -> dict:
    """审计视图：最近运行记录 + 成功率 / 平均延迟 / 触发方式分布。"""
    runs = _registry.recent_runs(limit=limit, skill_id=skill_id)
    return {"count": len(runs), "runs": runs, "stats": _registry.stats(skill_id)}


@router.get("/{skill_id}")
def skill_detail(skill_id: str) -> dict:
    """技能详情：清单 + 提示词正文 + 运行统计。"""
    spec = _registry.get(skill_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"技能不存在：{skill_id}")
    data = spec.public_dict(include_prompt=True)
    data["stats"] = _registry.stats(skill_id)
    return data


@router.post("/{skill_id}/status", dependencies=[Depends(require_internal)])
def set_status(skill_id: str, req: StatusIn) -> dict:
    """启用 / 停用技能；覆盖状态落 data/skills/skill_state.json。"""
    try:
        spec = _registry.set_status(skill_id, req.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": spec.id, "status": spec.status}
