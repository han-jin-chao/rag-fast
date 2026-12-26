"""跨会话用户画像 / 长期事实存储（文件后端）。

按 user_id（而非 thread_id）沉淀，落盘为 ``{base_dir}/profile_{user_id}.json``：
    {"user_id": ..., "profile": [...], "fact": [...], "updated_at": ...}

设计要点：
- 跨会话：同一用户换会话仍能复用长期偏好 / 事实（thread_id 会随会话变化）。
- 去重：content 忽略大小写与首尾空白后已存在则不重复添加。
- 上限：单类条目超过 profile_max_items 时丢最旧、留最新。
- 路径安全：user_id 来自 ``thread_id.split("_", 1)[0]``，可能含奇怪字符，
  拒绝 ``/`` ``\\`` ``..`` 与空串（参考 ai-service 的 _check_thread_id）。
- 绝不抛异常：公开方法内部 try/except，失败时降级为空结构 / False / ""，
  用 logging 记 warning（不 print）。

SQL Server 版见 sql_profile.py，两者公共方法签名完全一致。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from ..config import MEMORY_DIR, MEMORY_ENHANCE

log = logging.getLogger(__name__)

# 允许的条目类型：偏好画像 / 长期事实
_KINDS = ("profile", "fact")

# 渲染小节标题（主 agent 直接塞进 system prompt）
_HEADERS = {"profile": "【长期画像】", "fact": "【长期事实】"}


def _safe_user_id(user_id: str) -> bool:
    """user_id 会拼进文件路径，拒绝路径分隔符 / 穿越序列 / 空串。"""
    if not user_id:
        return False
    return "/" not in user_id and "\\" not in user_id and ".." not in user_id


def _build_text(profile: list[str], fact: list[str]) -> str:
    """把两类条目拼成可注入文本；空列表对应的小节整段省略。"""
    parts: list[str] = []
    for kind, items in (("profile", profile), ("fact", fact)):
        if items:
            parts.append(_HEADERS[kind])
            parts.extend(f"- {item}" for item in items)
    return "\n".join(parts)


def _render_lists(profile: list[str], fact: list[str], max_chars: int) -> str:
    """渲染文本并在超限时从最旧的条目开始丢，优先保留靠后的（更新的）。

    返回文本保证总长度 ≤ max_chars；两条列表都为空时返回 ""。
    """
    profile = [str(x) for x in profile]
    fact = [str(x) for x in fact]
    # 丢掉最旧条目（先丢 profile 头部，再丢 fact 头部），直到仅剩一条或已放得下
    while len(profile) + len(fact) > 1 and len(_build_text(profile, fact)) > max_chars:
        if profile:
            profile.pop(0)
        else:
            fact.pop(0)
    text = _build_text(profile, fact)
    if len(text) > max_chars:  # 仅剩的一条自身也超限：硬截断保底
        text = text[:max_chars]
    return text


class UserProfileStore:
    """文件后端画像存储；SQL Server 版（sql_profile）复用同一套公共逻辑。"""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self.base_dir = Path(base_dir if base_dir is not None else MEMORY_DIR)

    # ---- 存储层钩子（SQL Server 版只覆盖这三个）----
    def _path(self, user_id: str) -> Path:
        return self.base_dir / f"profile_{user_id}.json"

    def _load(self, user_id: str) -> dict:
        path = self._path(user_id)
        if not path.exists():
            return {"profile": [], "fact": []}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"profile": [], "fact": []}
        return {
            "profile": [str(x) for x in raw.get("profile", [])],
            "fact": [str(x) for x in raw.get("fact", [])],
        }

    def _save(self, user_id: str, data: dict) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "user_id": user_id,
            "profile": data.get("profile", []),
            "fact": data.get("fact", []),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self._path(user_id).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _delete(self, user_id: str) -> None:
        path = self._path(user_id)
        if path.exists():
            path.unlink()

    # ---- 公共接口 ----
    def get(self, user_id: str) -> dict:
        """读取某用户的画像与事实；user_id 非法或读取失败时返回空结构。"""
        try:
            if not _safe_user_id(user_id):
                return {"profile": [], "fact": []}
            return self._load(user_id)
        except Exception as exc:  # noqa: BLE001 绝不抛异常
            log.warning("读取用户画像失败 user_id=%s: %s", user_id, exc)
            return {"profile": [], "fact": []}

    def add(self, user_id: str, kind: str, content: str) -> bool:
        """追加一条画像 / 事实；去重、上限、非法输入、异常均返回 False。"""
        try:
            if not MEMORY_ENHANCE.get("profile_enabled", True):
                return False
            if kind not in _KINDS or not _safe_user_id(user_id):
                return False
            text = str(content).strip() if content is not None else ""
            if not text:
                return False
            data = self._load(user_id)
            items = data[kind]
            if any(x.strip().lower() == text.lower() for x in items):
                return False  # 已存在（忽略大小写与首尾空白）：不重复添加
            items.append(text)
            max_items = int(MEMORY_ENHANCE.get("profile_max_items", 40))
            if max_items >= 0 and len(items) > max_items:
                data[kind] = items[-max_items:] if max_items else []
            self._save(user_id, data)
            return True
        except Exception as exc:  # noqa: BLE001 绝不抛异常
            log.warning("写入用户画像失败 user_id=%s kind=%s: %s", user_id, kind, exc)
            return False

    def clear(self, user_id: str) -> None:
        """清空某用户的全部画像与事实；user_id 非法或失败时静默返回。"""
        try:
            if not _safe_user_id(user_id):
                return
            self._delete(user_id)
        except Exception as exc:  # noqa: BLE001 绝不抛异常
            log.warning("清空用户画像失败 user_id=%s: %s", user_id, exc)

    def render(self, user_id: str, max_chars: int | None = None) -> str:
        """把某用户的画像 / 事实拼成可注入 system prompt 的文本；空则返回 ""。"""
        try:
            if not MEMORY_ENHANCE.get("profile_enabled", True):
                return ""
            if not _safe_user_id(user_id):
                return ""
            if max_chars is None:
                max_chars = int(MEMORY_ENHANCE.get("profile_inject_chars", 1200))
            data = self._load(user_id)
            return _render_lists(data.get("profile", []), data.get("fact", []), max_chars)
        except Exception as exc:  # noqa: BLE001 绝不抛异常
            log.warning("渲染用户画像失败 user_id=%s: %s", user_id, exc)
            return ""

    def close(self) -> None:
        """文件后端无需释放资源。"""
