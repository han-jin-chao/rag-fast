"""企业级 Skill 运行时：输入契约校验、知识库依据检索、流式执行与审计。"""

from __future__ import annotations

import time

from .governance import (
    can_approve,
    can_use,
    needs_human_confirmation,
)
from .registry import registry
from .schema import Skill


class SkillError(RuntimeError):
    """技能执行前的业务错误基类。"""


class SkillNotFoundError(SkillError):
    pass


class SkillDisabledError(SkillError):
    pass


class SkillInputError(SkillError):
    pass


class SkillAccessError(SkillError):
    """无权限、技能未生效或已过期。"""


class SkillConfirmationRequired(SkillError):
    """技能要求人工确认，但本次请求未提供有效确认。"""

    def __init__(self, message: str, skill: Skill | None = None):
        super().__init__(message)
        self.skill = skill


def validate_inputs(skill: Skill, inputs: dict | None) -> dict[str, str]:
    """按清单 inputs 契约做必填校验与长度截断。"""
    raw = inputs or {}
    cleaned: dict[str, str] = {}
    for spec in skill.inputs:
        name = str(spec.get("name") or "")
        value = raw.get(name)
        text = "" if value is None else str(value).strip()
        label = spec.get("label") or spec.get("description") or name
        if spec.get("required") and not text:
            raise SkillInputError(f"缺少必填输入：{label}（{name}）")
        max_chars = int(
            spec.get("max_chars") or skill.limits.get("max_input_chars", 24000)
        )
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n…（内容超长已截断，原长 {len(text)} 字）"
        cleaned[name] = text
    return cleaned


def build_retrieval_context(
    skill: Skill, cleaned_inputs: dict[str, str], retriever
) -> str:
    """按技能检索配置查知识库，返回截断后的参考片段。"""
    retrieval = skill.retrieval or {}
    if not retrieval.get("enabled") or retriever is None:
        return ""
    text_all = "\n".join(v for v in cleaned_inputs.values() if v)
    hits = [t for t in skill.triggers if t.lower() in text_all.lower()]
    query = str(retrieval.get("query") or "").strip()
    if not query:
        query = " ".join(hits[:10]) + " " + text_all[:300]
    query = query.strip() or skill.description
    try:
        nodes = retriever.retrieve(query)
    except Exception:
        return ""
    if not nodes:
        return ""
    from ..retriever import format_retrieved_nodes

    context = format_retrieved_nodes(nodes)
    max_chars = int(retrieval.get("max_context_chars", 6000))
    if len(context) > max_chars:
        context = context[:max_chars] + "\n…（知识库片段过长已截断）"
    return context


def build_messages(skill: Skill, cleaned_inputs: dict[str, str], kb_context: str):
    """渲染技能提示词 + 输入数据 + 知识库片段为 LLM 消息。"""
    sections: list[str] = []
    for spec in skill.inputs:
        name = str(spec.get("name") or "")
        value = cleaned_inputs.get(name, "")
        if not value:
            continue
        label = spec.get("label") or spec.get("description") or name
        sections.append(f"【{label}】\n{value}")
    if kb_context:
        sections.append(f"【知识库参考片段】\n{kb_context}")
    sections.append("请严格按照上述技能规范完成本次任务。")
    return [
        ("system", skill.prompt),
        ("user", "\n\n".join(sections)),
    ]


def authorize_skill(skill: Skill, principal=None) -> None:
    allowed, reason = can_use(skill, principal)
    if not allowed:
        registry.audit(
            skill.id,
            "authorize",
            ok=False,
            detail=f"actor={getattr(principal, 'actor', 'system')} {reason}",
        )
        raise SkillAccessError(reason)


def require_confirmation(skill: Skill, principal=None, confirmed: bool = False) -> None:
    """高风险技能必须显式确认；确认人角色还需满足 approver_roles。"""
    if not needs_human_confirmation(skill):
        return
    if not confirmed:
        raise SkillConfirmationRequired(
            f"技能「{skill.name}」属于高风险/需人工复核流程，"
            "请确认输入资料与处理要求后再次点击运行。",
            skill=skill,
        )
    if not can_approve(skill, principal):
        registry.audit(
            skill.id,
            "confirm",
            ok=False,
            detail=f"actor={getattr(principal, 'actor', 'system')} 无确认权限",
        )
        raise SkillAccessError("当前用户不在该技能的人工确认人角色范围内")
    registry.audit(
        skill.id,
        "confirm",
        ok=True,
        detail=f"confirmer={getattr(principal, 'actor', 'system')}",
    )


def run_skill_stream(
    skill_id: str,
    inputs: dict | None,
    index=None,
    retriever=None,
    principal=None,
    confirmed: bool = False,
):
    """执行指定技能并流式返回文本片段；治理校验失败或执行异常时审计并抛异常。"""
    skill = registry.get(skill_id)
    if skill is None:
        raise SkillNotFoundError(f"技能不存在：{skill_id}")
    if skill.status != "active":
        raise SkillDisabledError(f"技能未启用：{skill_id}（当前状态 {skill.status}）")
    authorize_skill(skill, principal)
    require_confirmation(skill, principal, confirmed)
    cleaned = validate_inputs(skill, inputs)

    if retriever is None and index is not None and skill.retrieval.get("enabled"):
        from ..retriever import build_retriever

        retriever = build_retriever(index, skill.retrieval.get("mode", "fast"))
    kb_context = build_retrieval_context(skill, cleaned, retriever)

    from ..llm import make_chat_llm

    temperature = float(skill.llm.get("temperature", 0.1))
    llm = make_chat_llm(temperature=temperature, streaming=True)
    messages = build_messages(skill, cleaned, kb_context)

    start = time.perf_counter()
    chars = 0
    try:
        for chunk in llm.stream(messages):
            text = getattr(chunk, "content", "") or ""
            if not text:
                continue
            chars += len(text)
            yield text
        registry.audit(
            skill_id,
            "run",
            ok=True,
            latency_ms=int((time.perf_counter() - start) * 1000),
            detail=(
                f"actor={getattr(principal, 'actor', 'system')} "
                f"confirmed={bool(confirmed)} output_chars={chars}"
            ),
        )
    except Exception as exc:
        registry.audit(
            skill_id,
            "run",
            ok=False,
            latency_ms=int((time.perf_counter() - start) * 1000),
            detail=f"actor={getattr(principal, 'actor', 'system')} {exc}",
        )
        raise


def catalog_text(principal=None) -> str:
    """给 Agent 工具用的可用技能目录文本（按当前用户权限过滤）。"""
    skills = registry.list_skills(status="active", principal=principal)
    if not skills:
        return "当前没有可用的企业技能"
    lines = ["可用企业技能（需要时调用 load_skill 读取完整操作规范）："]
    for s in skills:
        lines.append(f"- {s.id} v{s.version} [{s.category}] {s.name}：{s.description}")
    return "\n".join(lines)


def instruction_text(skill_id: str, principal=None) -> str:
    """给 Agent 工具用的单个技能完整说明书文本（含治理约束）。"""
    skill = registry.get(skill_id)
    if skill is None:
        return f"[未找到技能] {skill_id}"
    if skill.status != "active":
        return f"[技能未启用] {skill_id}（状态：{skill.status}）"
    allowed, reason = can_use(skill, principal)
    if not allowed:
        return f"[技能不可用] {reason}"
    if needs_human_confirmation(skill):
        return (
            f"[技能需人工确认] {skill.name}（{skill.id}）属于高风险/需复核流程，"
            "不能由 Agent 在普通对话中自动执行；请引导用户到「技能中心」，"
            "核对输入后由有权限的人员确认运行。"
        )
    lines = [
        f"技能：{skill.name}（{skill.id} v{skill.version}，负责人：{skill.owner or '未指定'}）",
        f"说明：{skill.description}",
        f"触发场景：{'、'.join(skill.triggers)}",
        f"允许使用的工具：{', '.join(skill.allowed_tools) or '无'}",
    ]
    if needs_human_confirmation(skill):
        lines.append("本技能需要人工确认后执行；普通聊天路由不会自动触发。")
    if skill.valid_until:
        lines.append(f"有效期至：{skill.valid_until}")
    if skill.inputs:
        lines.append("输入要求：")
        for spec in skill.inputs:
            req = "必填" if spec.get("required") else "可选"
            lines.append(
                f"- {spec.get('name')}（{spec.get('label') or spec.get('description') or ''}，{req}）"
            )
    lines += ["", "操作规范：", skill.prompt]
    return "\n".join(lines)
