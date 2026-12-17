"""技能治理：有效期、调用权限、人工确认与失败回退策略。"""

from __future__ import annotations

from datetime import date

from .access import Principal
from .schema import Skill


class SkillAccessError(RuntimeError):
    """无权限 / 不在有效期等治理拦截。"""


def is_within_validity(skill: Skill, today: date | None = None) -> bool:
    current = today or date.today()
    if skill.valid_from and current.isoformat() < skill.valid_from:
        return False
    if skill.valid_until and current.isoformat() > skill.valid_until:
        return False
    return True


def validity_reason(skill: Skill) -> str:
    today = date.today().isoformat()
    if skill.valid_from and today < skill.valid_from:
        return f"技能尚未生效（生效日期 {skill.valid_from}）"
    if skill.valid_until and today > skill.valid_until:
        return f"技能已过有效期（失效日期 {skill.valid_until}）"
    return ""


def can_use(skill: Skill, principal: Principal | None) -> tuple[bool, str]:
    """校验角色/部门权限；permissions 为空表示所有登录用户可用。"""
    if not is_within_validity(skill):
        return False, validity_reason(skill)
    if principal is None:
        # AI 内网直连 / CLI 调试：按系统身份放行，生产由后端强制透传用户
        return True, ""
    permissions = skill.permissions or {}
    roles = {str(r).upper() for r in permissions.get("roles") or []}
    departments = {str(d) for d in permissions.get("departments") or []}
    if not roles and not departments:
        return True, ""
    role = (principal.role or "USER").upper()
    if principal.is_admin:
        return True, ""
    if roles and role not in roles:
        return False, f"当前角色 {role} 无权使用技能 {skill.id}"
    if departments and principal.department not in departments:
        return False, f"当前部门无权使用技能 {skill.id}"
    return True, ""


def needs_human_confirmation(skill: Skill) -> bool:
    review = skill.human_review or {}
    return bool(review.get("required"))


def can_approve(skill: Skill, principal: Principal | None) -> bool:
    if principal is None:
        return True
    roles = {
        str(r).upper()
        for r in (skill.human_review or {}).get("approver_roles") or ["ADMIN"]
    }
    return (principal.role or "USER").upper() in roles


def fallback_message(skill: Skill, error: Exception | None = None) -> str:
    fallback = skill.fallback or {}
    message = str(fallback.get("message") or "").strip()
    if not message:
        message = (
            f"技能「{skill.name}」暂时无法完成本次处理，已停止自动执行。"
            "请补充更完整的资料后重试，或联系管理员人工处理。"
        )
    if error and fallback.get("show_error"):
        message += f"\n（{error}）"
    return message


def fallback_strategy(skill: Skill) -> str:
    return str((skill.fallback or {}).get("strategy") or "message")
