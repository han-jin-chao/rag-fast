"""企业级 Skill 清单模型与校验：YAML frontmatter + Markdown 提示词正文。"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from dataclasses import dataclass, field
from pathlib import Path

import yaml

VALID_STATUS = ("active", "draft", "deprecated", "disabled")
_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


@dataclass
class Skill:
    """一个可版本化、可校验、可审计的领域技能。"""

    id: str
    name: str
    version: str
    status: str
    category: str
    description: str
    owner: str
    triggers: list[str]
    allowed_tools: list[str]
    inputs: list[dict]
    retrieval: dict
    limits: dict
    llm: dict
    permissions: dict
    valid_from: str
    valid_until: str
    human_review: dict
    fallback: dict
    examples: list[str]
    changelog: list[dict]
    prompt: str
    path: str
    checksum: str = ""
    raw_meta: dict = field(default_factory=dict)

    def public_dict(self, include_prompt: bool = False) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "status": self.status,
            "category": self.category,
            "description": self.description,
            "owner": self.owner,
            "triggers": self.triggers,
            "allowed_tools": self.allowed_tools,
            "inputs": self.inputs,
            "retrieval": self.retrieval,
            "limits": self.limits,
            "llm": self.llm,
            "permissions": self.permissions,
            "valid_from": self.valid_from,
            "valid_until": self.valid_until,
            "human_review": self.human_review,
            "fallback": self.fallback,
            "examples": self.examples,
            "changelog": self.changelog,
            "checksum": self.checksum,
        }
        if include_prompt:
            data["prompt"] = self.prompt
        return data


def split_frontmatter(text: str) -> tuple[dict, str]:
    """拆出 YAML 清单与 Markdown 提示词正文。"""
    match = _FRONTMATTER_RE.match(text.replace("\r\n", "\n"))
    if not match:
        raise ValueError("缺少 YAML frontmatter（文件需以 --- 开头并以 --- 闭合）")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML frontmatter 语法错误：{exc}") from exc
    if not isinstance(meta, dict):
        raise ValueError("frontmatter 必须是键值映射")
    body = match.group(2).strip()
    if not body:
        raise ValueError("提示词正文不能为空")
    return meta, body


def validate_manifest(meta: dict, body: str) -> list[str]:
    """返回校验错误列表；空列表表示清单合法。"""
    errors: list[str] = []
    for key in (
        "id",
        "name",
        "version",
        "status",
        "category",
        "description",
        "triggers",
    ):
        if meta.get(key) in (None, "", []):
            errors.append(f"缺少必填字段 {key}")
    skill_id = str(meta.get("id") or "")
    if skill_id and not _ID_RE.match(skill_id):
        errors.append("id 只能是 2~50 位小写字母/数字/下划线，且以字母开头")
    if meta.get("version") and not _SEMVER_RE.match(str(meta.get("version"))):
        errors.append("version 必须是 x.y.z 语义化版本号")
    if meta.get("status") and meta.get("status") not in VALID_STATUS:
        errors.append(f"status 必须是 {'/'.join(VALID_STATUS)}")
    triggers = meta.get("triggers")
    if triggers is not None and (
        not isinstance(triggers, list)
        or not triggers
        or any(not isinstance(t, str) or not t.strip() for t in triggers)
    ):
        errors.append("triggers 必须是非空字符串列表")
    inputs = meta.get("inputs", [])
    if not isinstance(inputs, list):
        errors.append("inputs 必须是列表")
    else:
        seen: set[str] = set()
        for item in inputs:
            if not isinstance(item, dict) or not item.get("name"):
                errors.append("inputs 每项必须是含 name 的对象")
                break
            name = str(item["name"])
            if name in seen:
                errors.append(f"inputs 名称重复：{name}")
                break
            seen.add(name)
    retrieval = meta.get("retrieval", {})
    if not isinstance(retrieval, dict):
        errors.append("retrieval 必须是对象")
    elif retrieval.get("enabled") and retrieval.get("mode", "fast") not in (
        "fast",
        "deep",
    ):
        errors.append("retrieval.mode 只能是 fast 或 deep")
    permissions = meta.get("permissions", {})
    if not isinstance(permissions, dict):
        errors.append("permissions 必须是对象")
    else:
        for key in ("roles", "departments"):
            values = permissions.get(key, [])
            if not isinstance(values, list) or any(
                not isinstance(v, str) or not v.strip() for v in values
            ):
                errors.append(f"permissions.{key} 必须是字符串列表")
    for key in ("valid_from", "valid_until"):
        value = meta.get(key)
        if value not in (None, ""):
            try:
                date.fromisoformat(str(value)[:10])
            except ValueError:
                errors.append(f"{key} 必须是 YYYY-MM-DD 日期")
    if meta.get("valid_from") and meta.get("valid_until"):
        start = str(meta["valid_from"])[:10]
        end = str(meta["valid_until"])[:10]
        if start > end:
            errors.append("valid_from 不能晚于 valid_until")
    review = meta.get("human_review", {})
    if not isinstance(review, dict):
        errors.append("human_review 必须是对象")
    else:
        approvers = review.get("approver_roles", [])
        if not isinstance(approvers, list) or any(
            not isinstance(v, str) for v in approvers
        ):
            errors.append("human_review.approver_roles 必须是字符串列表")
    fallback = meta.get("fallback", {})
    if not isinstance(fallback, dict):
        errors.append("fallback 必须是对象")
    elif fallback.get("strategy", "message") not in ("message", "rag", "agent"):
        errors.append("fallback.strategy 只能是 message/rag/agent")
    if not body.strip():
        errors.append("提示词正文不能为空")
    return errors


def parse_skill_file(path: Path) -> Skill:
    """解析并校验单个 SKILL.md，失败抛 ValueError。"""
    raw = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(raw)
    errors = validate_manifest(meta, body)
    if errors:
        raise ValueError("; ".join(errors))
    return Skill(
        id=str(meta["id"]),
        name=str(meta["name"]),
        version=str(meta["version"]),
        status=str(meta["status"]),
        category=str(meta["category"]),
        description=str(meta["description"]),
        owner=str(meta.get("owner") or ""),
        triggers=[str(t).strip() for t in meta.get("triggers") or []],
        allowed_tools=[str(t) for t in meta.get("allowed_tools") or []],
        inputs=list(meta.get("inputs") or []),
        retrieval=dict(meta.get("retrieval") or {"enabled": False}),
        limits=dict(meta.get("limits") or {}),
        llm=dict(meta.get("llm") or {}),
        permissions=dict(meta.get("permissions") or {}),
        valid_from=str(meta.get("valid_from") or "")[:10],
        valid_until=str(meta.get("valid_until") or "")[:10],
        human_review=dict(meta.get("human_review") or {}),
        fallback=dict(meta.get("fallback") or {}),
        examples=[str(x) for x in meta.get("examples") or []],
        changelog=list(meta.get("changelog") or []),
        prompt=body,
        path=str(path),
        checksum=hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12],
        raw_meta=meta,
    )
