"""投标文件 / 技术规范书合规审核接口：独立功能，不依赖会话记忆与聊天上下文。

POST /review/bid  JSON: {file_name, document_text, requirements}
返回 SSE：{type:'delta', content} 增量文本 → {type:'done'} / {type:'error', message}
"""

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app_state import state
from identity import current_principal
from meter_kb.bid_review import build_kb_context, review_stream
from meter_kb.retriever import build_retriever
from meter_kb.skills import (
    Principal,
    SkillConfirmationRequired,
    authorize_skill,
    fallback_message,
    registry as skill_registry,
    require_confirmation,
)

router = APIRouter()


class BidReviewRequest(BaseModel):
    file_name: str = ""
    document_text: str = ""
    requirements: str = ""
    confirmed: bool = False


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/review/bid")
def review_bid(
    req: BidReviewRequest, principal: Principal = Depends(current_principal)
):
    if not (req.document_text or "").strip():
        return StreamingResponse(
            iter(
                [
                    _sse(
                        {
                            "type": "error",
                            "message": "未获取到文档正文，请确认上传的文件支持解析且包含文字。",
                        }
                    )
                ]
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    question = f"请审核文件《{req.file_name or '未命名文档'}》"
    if (req.requirements or "").strip():
        question += f"。补充审核要求：{req.requirements.strip()}"

    def gen():
        skill = skill_registry.get("bid_review")
        started = False
        try:
            if skill is not None:
                authorize_skill(skill, principal)
                # 技能执行标识：告知前端本次审核由哪个企业技能驱动
                yield _sse(
                    {
                        "type": "skill",
                        "skillId": skill.id,
                        "skillName": skill.name,
                        "skillVersion": skill.version,
                    }
                )
                require_confirmation(skill, principal, req.confirmed)
            kb_context = build_kb_context(
                build_retriever(state.index, "fast"), req.document_text
            )
            for chunk in review_stream(question, req.document_text, kb_context):
                started = True
                yield _sse({"type": "delta", "content": chunk})
            yield _sse({"type": "done"})
        except SkillConfirmationRequired as exc:
            yield _sse(
                {
                    "type": "confirmation_required",
                    "skillId": "bid_review",
                    "skillName": "投标文件合规审核",
                    "message": str(exc),
                }
            )
            yield _sse({"type": "done"})
        except Exception as exc:
            if skill is not None and not started:
                yield _sse({"type": "delta", "content": fallback_message(skill, exc)})
                yield _sse({"type": "done"})
            else:
                yield _sse({"type": "error", "message": f"审核失败：{exc}"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
