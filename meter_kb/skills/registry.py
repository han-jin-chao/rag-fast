"""企业级 Skill 注册中心：目录扫描、清单校验、热加载、启停与审计日志。"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from .schema import VALID_STATUS, Skill, parse_skill_file

_SKILLS_DIR = Path(__file__).resolve().parent


class SkillRegistry:
    """进程内技能注册表；SKILL.md 为唯一事实来源，状态覆盖与审计落 data/skills。"""

    def __init__(self, skills_dir: Path | None = None, data_dir: Path | None = None):
        self._dir = Path(skills_dir or _SKILLS_DIR)
        self._data_dir = Path(data_dir or (Path.cwd() / "data" / "skills"))
        self._state_file = self._data_dir / "skill_state.json"
        self._audit_file = self._data_dir / "skill_audit.jsonl"
        self._lock = threading.RLock()
        self._skills: dict[str, Skill] = {}
        self._errors: list[dict] = []
        self._overrides: dict[str, str] = {}
        self._load_overrides()
        self.reload()

    def _load_overrides(self) -> None:
        try:
            if self._state_file.is_file():
                raw = json.loads(self._state_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._overrides = {
                        str(k): str(v) for k, v in raw.items() if v in VALID_STATUS
                    }
        except Exception:
            self._overrides = {}

    def _save_overrides(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(
            json.dumps(self._overrides, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def reload(self) -> dict:
        """重新扫描技能目录；单个技能非法只记录错误，不影响其余技能加载。"""
        skills: dict[str, Skill] = {}
        errors: list[dict] = []
        for path in sorted(self._dir.glob("*/SKILL.md")):
            try:
                skill = parse_skill_file(path)
            except Exception as exc:
                errors.append({"path": str(path), "error": str(exc)})
                continue
            if skill.id in skills:
                errors.append({"path": str(path), "error": f"技能 id 重复：{skill.id}"})
                continue
            override = self._overrides.get(skill.id)
            if override:
                skill.status = override
            skills[skill.id] = skill
        with self._lock:
            self._skills = skills
            self._errors = errors
        return {
            "total": len(skills),
            "active": sum(1 for s in skills.values() if s.status == "active"),
            "errors": errors,
        }

    def list_skills(
        self,
        status: str | None = None,
        principal=None,
        include_unavailable: bool = False,
    ) -> list[Skill]:
        """列出技能；默认不过滤权限，管理端可看全部，调用方传 principal 过滤。"""
        with self._lock:
            items = list(self._skills.values())
        if status:
            items = [s for s in items if s.status == status]
        if principal is not None and not include_unavailable:
            from .governance import can_use

            items = [s for s in items if can_use(s, principal)[0]]
        return sorted(items, key=lambda s: s.id)

    def get(self, skill_id: str) -> Skill | None:
        with self._lock:
            return self._skills.get(skill_id)

    def match(
        self, question: str, principal=None, for_route: bool = False
    ) -> list[tuple[Skill, int]]:
        """按触发词命中数给 active 技能排序，用于路由或候选技能推荐。

        for_route=True 时跳过需要人工确认的技能：这类技能必须由用户在
        技能中心明确确认后运行，不能在普通聊天里被自动触发。
        """
        from .governance import can_use, is_within_validity, needs_human_confirmation

        q = (question or "").lower()
        scored: list[tuple[Skill, int]] = []
        for skill in self.list_skills(status="active"):
            if not is_within_validity(skill):
                continue
            allowed, _ = can_use(skill, principal)
            if not allowed:
                continue
            if for_route and needs_human_confirmation(skill):
                continue
            score = sum(1 for t in skill.triggers if t.lower() in q)
            if score > 0:
                scored.append((skill, score))
        return sorted(scored, key=lambda item: (-item[1], item[0].id))

    def set_status(self, skill_id: str, status: str) -> Skill:
        if status not in VALID_STATUS:
            raise ValueError(f"status 必须是 {'/'.join(VALID_STATUS)}")
        with self._lock:
            skill = self._skills.get(skill_id)
            if skill is None:
                raise KeyError(f"技能不存在：{skill_id}")
            skill.status = status
            self._overrides[skill_id] = status
            self._save_overrides()
            return skill

    def audit(
        self,
        skill_id: str,
        action: str,
        ok: bool = True,
        latency_ms: int = 0,
        detail: str = "",
    ) -> None:
        """追加一条技能审计记录到 JSONL（审计 / 用量统计）。"""
        record = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "skill_id": skill_id,
            "action": action,
            "ok": ok,
            "latency_ms": latency_ms,
            "detail": detail[:500],
        }
        try:
            with self._lock:
                self._data_dir.mkdir(parents=True, exist_ok=True)
                with self._audit_file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            # 审计失败不影响主流程
            pass

    def recent_audit(self, limit: int = 50, skill_id: str | None = None) -> list[dict]:
        if not self._audit_file.is_file():
            return []
        try:
            lines = self._audit_file.read_text(encoding="utf-8").splitlines()
        except Exception:
            return []
        result: list[dict] = []
        for line in lines[-max(limit * 3, limit) :]:
            try:
                item = json.loads(line)
            except Exception:
                continue
            if skill_id and item.get("skill_id") != skill_id:
                continue
            result.append(item)
        return result[-limit:]

    @property
    def errors(self) -> list[dict]:
        with self._lock:
            return list(self._errors)


# 全局单例：进程内共享，热加载 / 启停状态一致
registry = SkillRegistry()
