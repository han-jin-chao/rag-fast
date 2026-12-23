"""对话记忆归档存储（文件 jsonl，参考 meter_kb.memory.store 精简）。

职责：按 thread_id 追加归档每轮对话原文，支持清空与列出。
摘要压缩（compact_if_needed）骨架阶段保留接口、执行轻量截断，后续可接 LLM 摘要。
"""

from __future__ import annotations

import json

from pathlib import Path

from ..config import COMPACT_EVERY, KEEP_RECENT, MEMORY_DIR


class MemoryStore:
    """线程级归档存储（append-only jsonl）。"""

    def __init__(self, work_dir: str = MEMORY_DIR):
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _archive_path(self, thread_id: str) -> Path:
        safe = "".join(c for c in thread_id if c.isalnum() or c in "-_")
        return self.work_dir / f"archive-{safe}.jsonl"

    def archive_append(self, thread_id: str, role: str, content: str) -> None:
        row = {"role": role, "content": content}
        with self._archive_path(thread_id).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def clear_archive(self, thread_id: str) -> None:
        path = self._archive_path(thread_id)
        if path.exists():
            path.unlink()

    def list_archive(self, thread_id: str) -> list[dict]:
        path = self._archive_path(thread_id)
        if not path.exists():
            return []
        rows = []
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows

    def compact_if_needed(self, agent, config: dict, thread_id: str) -> None:
        """骨架：达到轮次阈值时做一次轻量归档整理（保留最近 KEEP_RECENT 轮）。"""
        rows = self.list_archive(thread_id)
        # 一轮 = human + ai 两条；超过阈值且超过保留轮数时，截断旧文
        max_rows = COMPACT_EVERY * 2
        keep_rows = KEEP_RECENT * 2
        if len(rows) <= max_rows or len(rows) <= keep_rows:
            return
        path = self._archive_path(thread_id)
        with path.open("w", encoding="utf-8") as f:
            for r in rows[-keep_rows:]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def finalize(self, agent, config: dict, thread_id: str) -> None:
        """会话结束钩子（骨架为空实现，保留接口供后续扩展）。"""


__all__ = ["MemoryStore"]
