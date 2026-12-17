"""企业级 Skill 子系统：清单校验、注册中心、运行时与审计。"""

from .access import Principal
from .governance import (
    can_approve,
    can_use,
    fallback_message,
    is_within_validity,
    needs_human_confirmation,
)
from .registry import SkillRegistry, registry
from .runtime import (
    SkillAccessError,
    SkillConfirmationRequired,
    SkillDisabledError,
    SkillError,
    SkillInputError,
    SkillNotFoundError,
    authorize_skill,
    catalog_text,
    instruction_text,
    require_confirmation,
    run_skill_stream,
)
from .schema import Skill, parse_skill_file

__all__ = [
    "Skill",
    "SkillRegistry",
    "registry",
    "parse_skill_file",
    "SkillError",
    "SkillNotFoundError",
    "SkillDisabledError",
    "SkillInputError",
    "SkillAccessError",
    "SkillConfirmationRequired",
    "Principal",
    "can_use",
    "can_approve",
    "is_within_validity",
    "needs_human_confirmation",
    "fallback_message",
    "authorize_skill",
    "require_confirmation",
    "run_skill_stream",
    "catalog_text",
    "instruction_text",
]
