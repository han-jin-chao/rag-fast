"""技能注册中心：目录扫描、启停覆盖、运行记录与聚合统计。

落盘约定（默认 ``data/skills/``，可用环境变量 ``ECOM_SKILLS_DATA_DIR`` 覆盖）：
  · ``skill_state.json`` —— 技能启停覆盖（id → active/disabled）
  · ``runs.jsonl``       —— 逐次运行记录（审计 + 成功率 / 延迟 / 触发方式聚合）
  · ``reviews.jsonl``    —— 高风险复核单（governance.create_review 写入）
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .schema import SkillSpec, checksum, parse_skill, validate_skill

VALID_STATUS = ("active", "disabled")
DEFAULT_DATA_DIR = "data/skills"


def default_data_dir() -> Path:
    """技能运行数据目录：环境变量优先，否则 cwd/data/skills。"""
    raw = os.environ.get("ECOM_SKILLS_DATA_DIR") or DEFAULT_DATA_DIR
    path = Path(raw)
    return path if path.is_absolute() else Path.cwd() / path


def default_skills_dir() -> Path:
    """内置技能目录（本包所在目录）。"""
    return Path(__file__).resolve().parent


class SkillRegistry:
    """进程内技能注册表；SKILL.md 为唯一事实来源，启停覆盖与运行记录落 data/skills。"""

    def __init__(
        self,
        skills_dir: str | Path | None = None,
        data_dir: str | Path | None = None,
    ):
        self._dir = Path(skills_dir) if skills_dir else default_skills_dir()
        self._data_dir = Path(data_dir) if data_dir else default_data_dir()
        self._state_file = self._data_dir / "skill_state.json"
        self._runs_file = self._data_dir / "runs.jsonl"
        self._lock = threading.RLock()
        self._skills: dict[str, SkillSpec] = {}
        self._errors: list[dict[str, str]] = []
        self._overrides: dict[str, str] = {}
        self._load_state()
        self.scan()

    # ------------------------------------------------------------------ #
    # 启停覆盖持久化
    # ------------------------------------------------------------------ #
    def _load_state(self) -> None:
        try:
            if self._state_file.is_file():
                raw = json.loads(self._state_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._overrides = {
                        str(k): str(v) for k, v in raw.items() if str(v) in VALID_STATUS
                    }
        except (OSError, ValueError):
            self._overrides = {}

    def _save_state(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(
            json.dumps(self._overrides, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # ------------------------------------------------------------------ #
    # 扫描
    # ------------------------------------------------------------------ #
    def scan(self, dir: str | Path | None = None) -> dict[str, Any]:
        """扫描技能目录（``*.md`` 与 ``*/SKILL.md``）；单个技能非法只记错误。"""
        target = Path(dir) if dir else self._dir
        paths: list[Path] = []
        seen: set[str] = set()
        for pattern in ("*.md", "*/SKILL.md"):
            for p in sorted(target.glob(pattern)):
                key = str(p)
                if key not in seen:
                    seen.add(key)
                    paths.append(p)

        skills: dict[str, SkillSpec] = {}
        errors: list[dict[str, str]] = []
        for path in paths:
            try:
                raw = path.read_text(encoding="utf-8")
            except OSError as exc:
                errors.append({"path": str(path), "error": f"读取失败：{exc}"})
                continue
            spec = parse_skill(raw)
            problems = validate_skill(spec)
            if problems:
                errors.append({"path": str(path), "error": "; ".join(problems)})
                continue
            if spec.id in skills:
                errors.append({"path": str(path), "error": f"技能 id 重复：{spec.id}"})
                continue
            spec.path = str(path)
            spec.checksum = checksum(raw)
            override = self._overrides.get(spec.id)
            if override:
                spec.status = override
            skills[spec.id] = spec

        with self._lock:
            self._skills = skills
            self._errors = errors
        return {"total": len(skills), "errors": errors}

    # ------------------------------------------------------------------ #
    # 查询 / 启停
    # ------------------------------------------------------------------ #
    def list(self) -> list[SkillSpec]:
        """列出全部技能（按 id 升序）。"""
        with self._lock:
            return sorted(self._skills.values(), key=lambda s: s.id)

    def get(self, skill_id: str) -> SkillSpec | None:
        with self._lock:
            return self._skills.get(skill_id)

    def set_status(self, skill_id: str, status: str) -> SkillSpec:
        """启停技能并落盘覆盖；status 非法抛 ValueError，技能不存在抛 KeyError。"""
        if status not in VALID_STATUS:
            raise ValueError(f"status 必须是 {'/'.join(VALID_STATUS)}")
        with self._lock:
            spec = self._skills.get(skill_id)
            if spec is None:
                raise KeyError(f"技能不存在：{skill_id}")
            spec.status = status
            self._overrides[skill_id] = status
            self._save_state()
            return spec

    @property
    def errors(self) -> list[dict[str, str]]:
        with self._lock:
            return list(self._errors)

    # ------------------------------------------------------------------ #
    # 运行记录与统计
    # ------------------------------------------------------------------ #
    def record_run(
        self,
        skill_id: str,
        actor: str,
        ok: bool,
        latency_ms: int | float = 0,
        trigger: str = "",
    ) -> None:
        """追加一条运行记录到 runs.jsonl；写盘失败不影响主流程。"""
        record = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "skill_id": str(skill_id),
            "actor": str(actor or "anonymous"),
            "ok": bool(ok),
            "latency_ms": float(latency_ms or 0),
            "trigger": str(trigger or ""),
        }
        try:
            with self._lock:
                self._data_dir.mkdir(parents=True, exist_ok=True)
                with self._runs_file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recent_runs(self, limit: int = 50, skill_id: str | None = None) -> list[dict[str, Any]]:
        """读取最近的运行记录（按时间倒序取前 limit 条）。"""
        if not self._runs_file.is_file():
            return []
        try:
            lines = self._runs_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        items: list[dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                items.append(item)
        if skill_id:
            items = [x for x in items if x.get("skill_id") == skill_id]
        return items[-max(limit, 1) :][::-1]

    def stats(self, skill_id: str | None = None) -> dict[str, Any]:
        """聚合成功率 / 平均延迟 / 触发方式分布。"""
        if not self._runs_file.is_file():
            return self._empty_stats()
        try:
            lines = self._runs_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return self._empty_stats()

        total = 0
        ok_count = 0
        latency_sum = 0.0
        latency_n = 0
        triggers: dict[str, int] = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if skill_id and item.get("skill_id") != skill_id:
                continue
            total += 1
            if item.get("ok"):
                ok_count += 1
            try:
                latency_sum += float(item.get("latency_ms") or 0)
                latency_n += 1
            except (TypeError, ValueError):
                pass
            trigger = str(item.get("trigger") or "unknown")
            triggers[trigger] = triggers.get(trigger, 0) + 1

        return {
            "skill_id": skill_id,
            "total": total,
            "ok": ok_count,
            "failed": total - ok_count,
            "success_rate": round(ok_count / total, 4) if total else 0.0,
            "avg_latency_ms": round(latency_sum / latency_n, 2) if latency_n else 0.0,
            "triggers": triggers,
        }

    @staticmethod
    def _empty_stats() -> dict[str, Any]:
        return {
            "skill_id": None,
            "total": 0,
            "ok": 0,
            "failed": 0,
            "success_rate": 0.0,
            "avg_latency_ms": 0.0,
            "triggers": {},
        }


# 全局单例：进程内共享，扫描 / 启停状态一致
registry = SkillRegistry()
