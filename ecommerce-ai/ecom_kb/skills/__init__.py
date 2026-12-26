"""技能子系统（项目B ecommerce-ai）：清单校验、注册中心、权限、治理与运行时。"""

from __future__ import annotations

from .access import can_use, is_expired
from .governance import create_review, needs_review
from .registry import VALID_STATUS, SkillRegistry, default_data_dir, registry
from .runtime import execute, load_skill_prompt
from .schema import (
    DESCRIPTION_MAX,
    DESCRIPTION_MIN,
    ID_PATTERN,
    SkillSpec,
    checksum,
    parse_skill,
    validate_skill,
)

__all__ = [
    "DESCRIPTION_MAX",
    "DESCRIPTION_MIN",
    "ID_PATTERN",
    "VALID_STATUS",
    "SkillRegistry",
    "SkillSpec",
    "can_use",
    "checksum",
    "create_review",
    "default_data_dir",
    "execute",
    "is_expired",
    "load_skill_prompt",
    "needs_review",
    "parse_skill",
    "registry",
    "validate_skill",
]
