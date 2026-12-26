"""技能执行台账：所有脚本统一在此追加一条 JSONL 记录。

约定：
- 落盘位置 <repo>/data/skills/runs.jsonl（append-only）
- 每条含 ts / skill / version / trigger / session_id / params / ok / error_type /
  note / duration_ms / tokens / scenario
- 用途：回答「这个技能被用过几次、成功几次、多快、谁在用、怎么触发的」
- 隐私：不记录 prompt 文本与文件内容（对齐 Uber 口径）

字段口径见 data/skills/optimization-report.md §4.2。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

LEDGER_REL = Path("data") / "skills" / "runs.jsonl"

# 触发方式
TRIGGER_AUTO = "auto"      # 模型自动选择
TRIGGER_MANUAL = "manual"  # 用户输入 /命令

# 错误类型
ERROR_TYPES = ("timeout", "not_found", "permission", "parse", "other")


def repo_root(start: str | os.PathLike | None = None) -> Path:
    """向上查找仓库根（同时存在 meter_kb/ 与 docker-compose.yml）。"""
    p = Path(start or os.getcwd()).resolve()
    for cand in (p, *p.parents):
        if (cand / "meter_kb").is_dir() and (cand / "docker-compose.yml").exists():
            return cand
    return p


def ledger_path(start: str | os.PathLike | None = None) -> Path:
    return repo_root(start) / LEDGER_REL


def record(
    skill: str,
    version: str = "",
    trigger: str = TRIGGER_AUTO,
    params: dict | None = None,
    ok: bool = True,
    error_type: str = "",
    note: str = "",
    duration_ms: int = 0,
    tokens: int = 0,
    scenario: str = "",
    session_id: str = "",
) -> dict:
    """追加一条技能执行记录。

    向后兼容：旧调用 `record(skill, params, ok, note, duration_ms)` 仍可用
    （第 2 个位置参数仍是 params）。
    """
    if trigger not in (TRIGGER_AUTO, TRIGGER_MANUAL):
        trigger = TRIGGER_AUTO
    if error_type and error_type not in ERROR_TYPES:
        error_type = "other"

    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "skill": skill,
        "version": version,
        "trigger": trigger,
        "session_id": session_id,
        "params": params or {},
        "ok": bool(ok),
        "error_type": error_type,
        "note": note[:500],
        "duration_ms": int(duration_ms),
        "tokens": int(tokens),
        "scenario": scenario,
    }
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def stats(skill: str | None = None) -> dict:
    """聚合台账：调用次数 / 成功率 / 错误类型 / 延迟分位 / 触发方式 / 独立会话。"""
    path = ledger_path()
    if not path.exists():
        return {"total": 0, "by_skill": {}}

    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if skill:
        rows = [r for r in rows if r.get("skill") == skill]

    by_skill: dict[str, dict] = {}
    for r in rows:
        s = r.get("skill", "?")
        d = by_skill.setdefault(
            s,
            {
                "total": 0, "ok": 0, "fail": 0, "last": "",
                "triggers": {}, "errors": {}, "sessions": set(),
                "durations": [], "tokens": 0,
            },
        )
        d["total"] += 1
        d["ok" if r.get("ok") else "fail"] += 1
        d["triggers"][r.get("trigger", "?")] = d["triggers"].get(r.get("trigger", "?"), 0) + 1
        if r.get("error_type"):
            d["errors"][r["error_type"]] = d["errors"].get(r["error_type"], 0) + 1
        if r.get("session_id"):
            d["sessions"].add(r["session_id"])
        if r.get("duration_ms"):
            d["durations"].append(int(r["duration_ms"]))
        d["tokens"] += int(r.get("tokens", 0))
        if r.get("ts", "") > d["last"]:
            d["last"] = r.get("ts", "")

    for d in by_skill.values():
        d["sessions"] = len(d["sessions"])
        d["durations"] = _percentiles(d["durations"])

    return {"total": len(rows), "by_skill": by_skill}


def _percentiles(values: list[int]) -> dict:
    if not values:
        return {"p50": 0, "p95": 0, "p99": 0}
    s = sorted(values)
    def pick(p: float) -> int:
        i = min(len(s) - 1, int(round((p / 100) * (len(s) - 1))))
        return s[i]
    return {"p50": pick(50), "p95": pick(95), "p99": pick(99)}


if __name__ == "__main__":
    import sys

    print(json.dumps(stats(sys.argv[1] if len(sys.argv) > 1 else None), ensure_ascii=False, indent=2))
