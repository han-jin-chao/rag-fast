"""技能调用方身份（由后端鉴权后透传，AI 服务不自行解析 JWT）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    user_id: str = ""
    username: str = ""
    role: str = "USER"
    department: str = ""

    @property
    def actor(self) -> str:
        return self.username or self.user_id or "anonymous"

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"


def principal_from_config(config) -> Principal | None:
    """从 LangChain config.configurable 的原始字段还原用户，避免不可序列化对象入图。"""
    if not config:
        return None
    values = config.get("configurable") or {}
    if not any(values.get(k) for k in ("user_id", "username", "role", "department")):
        return None
    return Principal(
        user_id=str(values.get("user_id") or ""),
        username=str(values.get("username") or ""),
        role=str(values.get("role") or "USER"),
        department=str(values.get("department") or ""),
    )


def identity_config(principal: Principal | None) -> dict:
    """写入 LangChain configurable 的身份字段（与 principal_from_config 对应）。"""
    if principal is None:
        return {}
    return {
        "user_id": principal.user_id,
        "username": principal.username,
        "role": principal.role,
        "department": principal.department,
    }
