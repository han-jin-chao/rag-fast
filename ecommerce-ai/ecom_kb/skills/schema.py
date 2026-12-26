"""技能清单模型与校验（项目B ecommerce-ai）。

设计口径：
  · frontmatter 用「简化版」解析：只支持扁平的 ``key: value`` 行，值支持内联列表
    ``[a, b]`` 与布尔 ``true/false``，不依赖 PyYAML，保证纯标准库环境可解析；
  · 正文（第二个 ``---`` 之后）即技能提示词，供拼进 system prompt；
  · 校验只做三件事：id 正则、version 语义化、description 长度。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

# id 规则：小写字母开头，总长 3~49，只允许小写字母 / 数字 / 连字符
ID_PATTERN = r"^[a-z][a-z0-9-]{2,48}$"
_ID_RE = re.compile(ID_PATTERN)
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_FRONTMATTER_RE = re.compile(r"^---[ \t]*\n(.*?)\n---[ \t]*\n?(.*)$", re.DOTALL)

DESCRIPTION_MIN = 10
DESCRIPTION_MAX = 1024


@dataclass
class SkillSpec:
    """一个可版本化、可校验、可审计的领域技能清单。"""

    id: str
    name: str
    version: str
    description: str
    inputs: list[Any] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    departments: list[str] = field(default_factory=list)
    high_risk: bool = False
    expires_at: str = ""
    changelog: list[Any] = field(default_factory=list)
    status: str = "active"
    prompt: str = ""
    path: str = ""
    checksum: str = ""

    def public_dict(self, include_prompt: bool = False) -> dict[str, Any]:
        """对外暴露的清单字典（默认不含提示词正文）。"""
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "roles": list(self.roles),
            "departments": list(self.departments),
            "high_risk": bool(self.high_risk),
            "expires_at": self.expires_at,
            "changelog": list(self.changelog),
            "status": self.status,
            "checksum": self.checksum,
        }
        if include_prompt:
            data["prompt"] = self.prompt
        return data


def _strip_quotes(text: str) -> str:
    t = (text or "").strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return t[1:-1]
    return t


def _parse_scalar(text: str) -> Any:
    """解析单个值：内联列表 / 布尔 / 字符串（去引号）。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_strip_quotes(part) for part in inner.split(",") if part.strip()]
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    return _strip_quotes(raw)


def _as_list(value: Any) -> list[str]:
    """把 frontmatter 值规整为字符串列表。"""
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def split_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    """拆出 frontmatter 键值与正文；没有 frontmatter 时返回 ({}, 全文)。"""
    text = (raw or "").replace("\r\n", "\n")
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text.strip()
    meta: dict[str, Any] = {}
    for line in match.group(1).split("\n"):
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = _parse_scalar(value)
    return meta, match.group(2).strip()


def parse_skill(raw: str) -> SkillSpec:
    """解析技能 markdown（frontmatter + 正文）为 SkillSpec。"""
    meta, body = split_frontmatter(raw)
    return SkillSpec(
        id=str(meta.get("id") or ""),
        name=str(meta.get("name") or ""),
        version=str(meta.get("version") or ""),
        description=str(meta.get("description") or ""),
        inputs=list(meta.get("inputs") or []) if isinstance(meta.get("inputs"), list) else [],
        outputs=_as_list(meta.get("outputs")),
        roles=_as_list(meta.get("roles")),
        departments=_as_list(meta.get("departments")),
        high_risk=_as_bool(meta.get("high_risk")),
        expires_at=str(meta.get("expires_at") or ""),
        changelog=list(meta.get("changelog") or []) if isinstance(meta.get("changelog"), list) else [],
        prompt=body,
    )


def validate_skill(spec: SkillSpec) -> list[str]:
    """返回校验错误列表；空列表表示清单合法。"""
    errors: list[str] = []
    if not _ID_RE.match(spec.id or ""):
        errors.append(
            f"id 不合法：{spec.id!r}（需匹配 {ID_PATTERN}，小写字母开头、3~49 位、只含小写字母/数字/连字符）"
        )
    if not _SEMVER_RE.match(spec.version or ""):
        errors.append(f"version 不合法：{spec.version!r}（需为 x.y.z 语义化版本号）")
    length = len(spec.description or "")
    if length < DESCRIPTION_MIN or length > DESCRIPTION_MAX:
        errors.append(
            f"description 长度需在 {DESCRIPTION_MIN}~{DESCRIPTION_MAX} 字之间，当前 {length} 字"
        )
    return errors


def checksum(raw: str) -> str:
    """技能原文的短校验和（sha256 前 12 位）。"""
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()[:12]
