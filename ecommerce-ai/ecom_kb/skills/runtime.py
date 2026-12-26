"""技能运行时：取提示词 + 串起 access → governance 的执行链路。"""

from __future__ import annotations

from typing import Any

from .access import can_use
from .governance import create_review, needs_review
from .registry import registry
from .schema import SkillSpec


def load_skill_prompt(skill_id: str) -> str:
    """返回技能正文（供拼进 system prompt）；技能不存在抛 KeyError。"""
    spec = registry.get(skill_id)
    if spec is None:
        raise KeyError(f"技能不存在：{skill_id}")
    return spec.prompt


def execute(
    spec: SkillSpec,
    inputs: dict[str, Any] | None = None,
    actor: str = "system",
    role: str = "USER",
    department: str = "",
) -> dict[str, Any]:
    """执行技能前的治理链路：access → governance → 返回结果字典。

    返回 ``{"ok": bool, "reason": str, "prompt": str}``：
      · 无权限 / 已过期 → ok=False，reason 说明原因；
      · 高风险需人工复核 → ok=False，reason 带复核单号（本次不执行）；
      · 通过 → ok=True，prompt 为技能正文。
    """
    allowed, reason = can_use(spec, role, department)
    if not allowed:
        registry.record_run(spec.id, actor, ok=False, latency_ms=0, trigger="access_denied")
        return {"ok": False, "reason": reason, "prompt": ""}

    if needs_review(spec):
        review_id = create_review(spec.id, actor)
        message = f"技能 {spec.id} 属高风险，需人工复核（复核单 {review_id}），本次未执行"
        registry.record_run(spec.id, actor, ok=False, latency_ms=0, trigger="needs_review")
        return {"ok": False, "reason": message, "prompt": ""}

    registry.record_run(spec.id, actor, ok=True, latency_ms=0, trigger="execute")
    return {"ok": True, "reason": "", "prompt": spec.prompt}
