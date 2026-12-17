"""企业级 Skill 管理接口：目录、详情、热加载、启停、运行（SSE）、审计。"""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app_state import state
from identity import current_principal
from meter_kb.skills import (
    Principal,
    SkillAccessError,
    SkillConfirmationRequired,
    SkillError,
    can_approve,
    can_use,
    fallback_message,
    registry,
)
from meter_kb.skills.governance import fallback_strategy
from meter_kb.skills.runtime import run_skill_stream

router = APIRouter()


class SkillRunRequest(BaseModel):
    inputs: dict = Field(default_factory=dict)
    # 高风险技能：用户在前端勾选确认后传 true，确认人角色由运行时校验
    confirmed: bool = False


class SkillStatusRequest(BaseModel):
    status: str


class SkillMatchRequest(BaseModel):
    question: str


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _require_admin(principal: Principal) -> None:
    if not principal.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可执行该操作")


def _decorate(skill, principal: Principal, include_prompt: bool = False) -> dict:
    allowed, reason = can_use(skill, principal)
    data = skill.public_dict(include_prompt=include_prompt and allowed)
    data["usable"] = allowed and skill.status == "active"
    data["can_confirm"] = can_approve(skill, principal)
    data["access_reason"] = reason
    if include_prompt and not allowed:
        data["prompt"] = ""
    return data


@router.get("/skills")
def list_skills(
    status: str | None = Query(default=None),
    principal: Principal = Depends(current_principal),
):
    items = registry.list_skills(status=status)
    return {
        "items": [_decorate(s, principal) for s in items],
        "errors": registry.errors,
        "total": len(items),
    }


@router.get("/skills/audit")
def skill_audit(
    limit: int = Query(default=50, ge=1, le=500),
    skill_id: str | None = Query(default=None),
    principal: Principal = Depends(current_principal),
):
    _require_admin(principal)
    return {"items": registry.recent_audit(limit=limit, skill_id=skill_id)}


@router.post("/skills/reload")
def reload_skills(principal: Principal = Depends(current_principal)):
    _require_admin(principal)
    result = registry.reload()
    registry.audit(
        "registry",
        "reload",
        ok=not result["errors"],
        detail=f"actor={principal.actor} {result}",
    )
    return result


@router.post("/skills/match")
def match_skills(
    req: SkillMatchRequest, principal: Principal = Depends(current_principal)
):
    matched = registry.match(req.question, principal=principal)
    return [{"id": s.id, "name": s.name, "score": score} for s, score in matched]


@router.get("/skills/{skill_id}")
def get_skill(skill_id: str, principal: Principal = Depends(current_principal)):
    skill = registry.get(skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail=f"技能不存在：{skill_id}")
    return _decorate(skill, principal, include_prompt=True)


@router.post("/skills/{skill_id}/status")
def set_skill_status(
    skill_id: str,
    req: SkillStatusRequest,
    principal: Principal = Depends(current_principal),
):
    _require_admin(principal)
    try:
        skill = registry.set_status(skill_id, req.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    registry.audit(
        skill_id, "set_status", ok=True, detail=f"actor={principal.actor} {req.status}"
    )
    return _decorate(skill, principal)


def _fallback_events(skill, req: SkillRunRequest, exc: Exception):
    """技能执行失败且尚未产生内容时，按清单 fallback 策略降级。"""
    strategy = fallback_strategy(skill)
    registry.audit(
        skill.id,
        "fallback",
        ok=False,
        detail=f"strategy={strategy} error={str(exc)[:300]}",
    )
    if strategy == "rag" and state.index is not None:
        try:
            from meter_kb.retriever import build_retriever
            from schemas import ChatRequest
            from services.rag_direct import rag_events

            query = " ".join(str(v) for v in req.inputs.values() if v)[:500]
            nodes = build_retriever(state.index, "fast").retrieve(query)
            if nodes:
                answer_parts: list[str] = []
                yield {"type": "warn", "message": "技能执行异常，已降级为知识库直答"}
                for event in rag_events(query, nodes, answer_parts):
                    if event.get("type") == "delta":
                        yield event
                return
        except Exception as fallback_exc:
            registry.audit(
                skill.id, "fallback", ok=False, detail=f"rag failed: {fallback_exc}"
            )
    elif strategy == "agent" and state.agents:
        try:
            from schemas import ChatRequest
            from services.agent_stream import agent_events

            question = " ".join(str(v) for v in req.inputs.values() if v)[:2000]
            fallback_req = ChatRequest(
                thread_id=f"skill-fallback-{uuid.uuid4().hex}",
                question=question,
                mode="fast",
            )
            answer_parts: list[str] = []
            yield {"type": "warn", "message": "技能执行异常，已降级为通用 Agent 处理"}
            yield from agent_events(
                fallback_req, "fast", answer_parts, domain_out=False
            )
            return
        except Exception as fallback_exc:
            registry.audit(
                skill.id, "fallback", ok=False, detail=f"agent failed: {fallback_exc}"
            )
    yield {"type": "delta", "content": fallback_message(skill, exc)}


@router.post("/skills/{skill_id}/run")
def run_skill(
    skill_id: str,
    req: SkillRunRequest,
    principal: Principal = Depends(current_principal),
):
    def gen():
        started = False
        try:
            for chunk in run_skill_stream(
                skill_id,
                req.inputs,
                index=state.index,
                principal=principal,
                confirmed=req.confirmed,
            ):
                started = True
                yield _sse({"type": "delta", "content": chunk})
            yield _sse({"type": "done"})
        except SkillConfirmationRequired as exc:
            skill = exc.skill
            yield _sse(
                {
                    "type": "confirmation_required",
                    "skillId": skill_id,
                    "skillName": skill.name if skill else skill_id,
                    "message": str(exc),
                }
            )
            yield _sse({"type": "done"})
        except SkillError as exc:
            yield _sse({"type": "error", "message": str(exc)})
        except Exception as exc:
            registry.audit(skill_id, "run", ok=False, detail=str(exc))
            skill = registry.get(skill_id)
            if skill is not None and not started:
                for event in _fallback_events(skill, req, exc):
                    yield _sse(event)
                yield _sse({"type": "done"})
            else:
                yield _sse({"type": "error", "message": f"技能执行失败：{exc}"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
