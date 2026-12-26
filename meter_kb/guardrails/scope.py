"""操作范围限制：按角色/部门推导可用文件、技能、联网开关与结果规模。

纯标准库，不依赖第三方包；apply_scope 只返回注入约束后的新参数字典，
不修改调用方传入的原始 args。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# 需要注入文件白名单的检索类工具
_FILE_SCOPED_TOOLS = {
    "search_meter_kb",
    "list_related_files",
    "compare_documents",
    "search_fault_cases",
    "recommend_meter_model",
}
# 需要校验联网开关的工具
_WEB_TOOLS = {"web_search"}
# 需要校验技能白名单的工具
_SKILL_TOOLS = {"load_skill"}
# 受问题长度兜底约束的入参字段
_QUESTION_FIELDS = ("question", "topic", "keyword", "requirements", "query")


@dataclass
class Scope:
    """一次调用允许的操作范围。空列表语义：allowed_files/allowed_skills 为空=不限制。"""

    allowed_files: list[str] = field(default_factory=list)
    allowed_skills: list[str] = field(default_factory=list)
    max_question_chars: int = 200
    max_results: int = 20
    allow_web: bool = False
    allowed_departments: list[str] = field(default_factory=list)


def apply_scope(tool_name: str, args: dict, scope: Scope | None) -> tuple[bool, str, dict]:
    """把范围约束注入参数，返回 (ok, reason, args')。

    - 检索类工具：scope.allowed_files 非空时注入 ``_allowed_files`` 白名单，
      并把 ``_max_results`` 一并下发，供后续检索层过滤/限量；
    - web_search：scope.allow_web=False 直接拒绝；
    - load_skill：skill_id 不在 allowed_skills 内拒绝；
    - 问题长度兜底：超长字段按 max_question_chars 截断。
    """
    new_args = dict(args or {})
    if scope is None:
        return True, "", new_args

    if tool_name in _FILE_SCOPED_TOOLS and scope.allowed_files:
        new_args["_allowed_files"] = list(scope.allowed_files)
        new_args.setdefault("_max_results", int(scope.max_results))

    if tool_name in _WEB_TOOLS and not scope.allow_web:
        return False, "当前角色/作用域不允许联网搜索", new_args

    if tool_name in _SKILL_TOOLS:
        skill_id = str(new_args.get("skill_id") or "").strip()
        if scope.allowed_skills and skill_id and skill_id not in scope.allowed_skills:
            return False, f"技能 {skill_id} 不在允许范围内", new_args

    limit = int(scope.max_question_chars or 0)
    if limit > 0:
        for key in _QUESTION_FIELDS:
            val = new_args.get(key)
            if isinstance(val, str) and len(val) > limit:
                new_args[key] = val[:limit]

    return True, "", new_args


def build_scope_from_principal(ctx) -> Scope:
    """按角色推导默认作用域：ADMIN=全量；REVIEWER=全量只读；USER=按部门限定且禁止联网。"""
    role = (str(getattr(ctx, "role", "") or "USER")).upper()
    is_admin = bool(getattr(ctx, "is_admin", False))
    department = str(getattr(ctx, "department", "") or "")

    if is_admin or role == "ADMIN":
        return Scope(allowed_files=[], allowed_skills=[], allow_web=True)
    if role == "REVIEWER":
        # 全量只读：可访问全部文档与技能，可联网（仍受二次确认约束）
        return Scope(allowed_files=[], allowed_skills=[], allow_web=True)
    # USER：默认禁止联网，按部门限定检索范围
    return Scope(
        allowed_files=[],
        allowed_skills=[],
        allow_web=False,
        allowed_departments=[department] if department else [],
    )
