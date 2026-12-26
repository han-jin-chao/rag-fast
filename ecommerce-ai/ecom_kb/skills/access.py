"""技能调用权限：角色 / 部门白名单与有效期判定。"""

from __future__ import annotations

from datetime import date

from .schema import SkillSpec

ADMIN_ROLE = "ADMIN"


def is_expired(spec: SkillSpec, today: date | None = None) -> bool:
    """技能是否已过期；expires_at 为空表示长期有效，格式非法按未过期处理。"""
    if not spec.expires_at:
        return False
    try:
        expiry = date.fromisoformat(str(spec.expires_at)[:10])
    except ValueError:
        return False
    return expiry < (today or date.today())


def can_use(spec: SkillSpec, role: str, department: str = "") -> tuple[bool, str]:
    """按 spec.roles / spec.departments 判定是否可用；返回 (是否可用, 拒绝原因)。

    口径：
      · 已过期 → 拒绝；
      · roles 与 departments 都为空 → 所有登录用户可用；
      · ADMIN 一律放行；
      · roles 非空时角色必须命中（大小写不敏感）；
      · departments 非空时部门必须命中。
    """
    if is_expired(spec):
        return False, f"技能 {spec.id} 已过期（expires_at={spec.expires_at}）"

    roles = {str(r).upper() for r in (spec.roles or []) if str(r).strip()}
    departments = {str(d) for d in (spec.departments or []) if str(d).strip()}
    if not roles and not departments:
        return True, ""

    current_role = (role or "USER").upper()
    if current_role == ADMIN_ROLE:
        return True, ""
    if roles and current_role not in roles:
        return False, f"角色 {current_role} 无权使用技能 {spec.id}"
    if departments and (department or "") not in departments:
        return False, f"部门 {department or '(空)'} 无权使用技能 {spec.id}"
    return True, ""
