"""Agent 越权防护接口：策略查询、决策校验、审批单管理与审计查询。

GET 接口供测试/调试；创建审批单与审批属写操作，显式要求内部令牌。
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from meter_kb.guardrails import (
    GUARD_POLICIES,
    GuardContext,
    approve_ticket,
    check_tool_call,
    create_ticket,
    list_tickets,
    recent_audit,
)
from security import require_internal

router = APIRouter(prefix="/guardrails", tags=["越权防护"])


class CheckRequest(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)
    role: str = "USER"
    department: str = ""
    isAdmin: bool = False
    confirmed: bool = False


class ApprovalCreateRequest(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)
    role: str = "USER"
    department: str = ""
    isAdmin: bool = False
    reason: str = ""


class ApprovalApproveRequest(BaseModel):
    role: str = "ADMIN"
    department: str = ""
    isAdmin: bool = True


def _ctx(role: str, department: str, is_admin: bool, confirmed: bool = False) -> GuardContext:
    return GuardContext(
        role=(role or "USER").upper(),
        department=department or "",
        is_admin=is_admin,
        confirmed=confirmed,
    )


@router.get("/policies")
def get_policies() -> dict:
    """返回每个工具的风险等级与最小角色策略摘要。"""
    return {"policies": GUARD_POLICIES, "total": len(GUARD_POLICIES)}


@router.post("/check")
def check(req: CheckRequest) -> dict:
    """按给定身份对一次工具调用做 guardrails 决策（测试/调试用）。"""
    ctx = _ctx(req.role, req.department, req.isAdmin, req.confirmed)
    decision = check_tool_call(req.tool, req.args, ctx)
    return decision.to_dict()


@router.post("/approvals", dependencies=[Depends(require_internal)])
def create_approval(req: ApprovalCreateRequest) -> dict:
    """为高风险工具调用创建审批单。"""
    ctx = _ctx(req.role, req.department, req.isAdmin, confirmed=True)
    ticket = create_ticket(req.tool, req.args, ctx, reason=req.reason)
    return ticket.to_dict()


@router.get("/approvals")
def list_approvals(
    status: str | None = Query(default=None),
    tool: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """按当前状态列出审批单（同一 ticket 取最后一条事件，支持过滤与分页）。"""
    return list_tickets(status=status, tool=tool, actor=actor,
                        limit=limit, offset=offset)


@router.post("/approvals/{ticket_id}/approve", dependencies=[Depends(require_internal)])
def approve(ticket_id: str, req: ApprovalApproveRequest) -> dict:
    """审批指定审批单（仅 ADMIN/REVIEWER）。"""
    ctx = _ctx(req.role, req.department, req.isAdmin)
    try:
        ticket = approve_ticket(ticket_id, ctx)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return ticket.to_dict()


@router.get("/audit")
def audit(
    limit: int = Query(default=100, ge=1, le=500),
    tool: str | None = Query(default=None),
    actor: str | None = Query(default=None),
) -> dict:
    """查询最近审计记录。"""
    return {"items": recent_audit(limit=limit, tool=tool, actor=actor)}
