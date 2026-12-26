"""记忆机制探针：演示并实测「短期记忆（会话内消息）」与「长期记忆（持久化）」的读写路径。

回应面经第 16 题「短期记忆和长期记忆分别怎么做」。

项目真实实现（meter_kb/memory/）：
  · 工作记忆 = langgraph checkpointer（SQLite: data/memory/checkpoints.db；SQL Server: checkpoints 表）
  · 归档层   = append-only jsonl（data/memory/archive_<thread_id>.jsonl），SQL Server 模式落 chat_archive 表
  · 整理层   = 每满 COMPACT_EVERY+KEEP_RECENT 轮，LLM 摘要压缩后 update_state 替换历史

本模块用纯标准库复现同一条读写链路（不依赖 langchain / langgraph），
目的是让面试现场「一条命令就能看到读写结果」，而不是只讲概念。
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

try:  # 配置可用时读取真实参数，缺失时用与 config.py 一致的默认值
    from ..config import COMPACT_EVERY, KEEP_RECENT, MEMORY_BACKEND, MEMORY_DIR
except Exception:  # noqa: BLE001 - 探针不应因配置导入失败而不可用
    COMPACT_EVERY = 3
    KEEP_RECENT = 2
    MEMORY_BACKEND = "sqlite"
    MEMORY_DIR = "data/memory"

_SUMMARY_PREFIX = "【历史摘要】"


def _chars(messages: list[dict]) -> int:
    return sum(len(str(m.get("content", ""))) for m in messages)


def short_term_probe() -> dict:
    """模拟会话内消息列表 + 阈值触发的摘要压缩（对应 MemoryStore.compact_if_needed）。

    返回：轮次、压缩前后消息条数与字符数、压缩轨迹。
    """
    messages: list[dict] = []
    trace: list[dict] = []
    threshold = COMPACT_EVERY + KEEP_RECENT

    for turn in range(1, 7):
        messages.append(
            {"role": "user", "content": f"第{turn}轮提问：0.5S 级电表在 Imax、cosφ=1 时的基本误差限是多少？"}
        )
        messages.append(
            {
                "role": "assistant",
                "content": f"第{turn}轮回答：依据《电表误差分析与检定规程》，0.5S 级在 0.05In≤I≤Imax、cosφ=1 时基本误差限为 ±0.5%。[来源:电表误差分析与检定规程.md]",
            }
        )
        turns = sum(1 for m in messages if m["role"] == "user")
        if turns >= threshold:
            before_count, before_chars = len(messages), _chars(messages)
            keep = messages[-(KEEP_RECENT * 2):]
            summary = {
                "role": "system",
                "content": f"{_SUMMARY_PREFIX}前 {turns - KEEP_RECENT} 轮已压缩：用户反复确认 0.5S 级误差限，结论 ±0.5%，来源《电表误差分析与检定规程》。",
            }
            messages = [summary] + keep
            trace.append(
                {
                    "at_turn": turns,
                    "before_messages": before_count,
                    "after_messages": len(messages),
                    "before_chars": before_chars,
                    "after_chars": _chars(messages),
                }
            )

    return {
        "kind": "short_term",
        "backend": "session message list (langgraph checkpointer 状态)",
        "config": {"COMPACT_EVERY": COMPACT_EVERY, "KEEP_RECENT": KEEP_RECENT, "threshold": threshold},
        "turns": 6,
        "messages": messages,
        "message_count": len(messages),
        "total_chars": _chars(messages),
        "compactions": trace,
    }


def long_term_probe() -> dict:
    """实测长期记忆的读写：SQLite checkpointer 表 + append-only jsonl 归档。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="meter_mem_probe_"))
    db_path = tmp_dir / "checkpoints.db"
    archive_path = tmp_dir / "archive_demo-thread.jsonl"

    # --- SQLite：模拟 LangGraph SqliteSaver 的 checkpoints 表读写 ---
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints ("
            "thread_id TEXT NOT NULL, checkpoint_id TEXT NOT NULL, payload TEXT NOT NULL, "
            "PRIMARY KEY (thread_id, checkpoint_id))"
        )
        for i in range(1, 4):
            conn.execute(
                "INSERT OR REPLACE INTO checkpoints (thread_id, checkpoint_id, payload) VALUES (?, ?, ?)",
                (
                    "demo-thread",
                    f"ckpt-{i:03d}",
                    json.dumps({"turn": i, "message": f"第 {i} 轮状态快照"}, ensure_ascii=False),
                ),
            )
        conn.commit()
        row = conn.execute(
            "SELECT checkpoint_id, payload FROM checkpoints WHERE thread_id = ? "
            "ORDER BY checkpoint_id DESC LIMIT 1",
            ("demo-thread",),
        ).fetchone()
        total = conn.execute(
            "SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", ("demo-thread",)
        ).fetchone()[0]
    finally:
        conn.close()

    # --- 归档层：append-only jsonl（每轮原文全量落盘，永不删） ---
    archived = [
        {"role": "user", "content": "0.5S 级电表基本误差限是多少？"},
        {"role": "assistant", "content": "±0.5%（0.05In≤I≤Imax，cosφ=1）。[来源:电表误差分析与检定规程.md]"},
        {"role": "user", "content": "那 1.0 级呢？"},
    ]
    with archive_path.open("a", encoding="utf-8") as f:
        for msg in archived:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
    read_back = [
        json.loads(line)
        for line in archive_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    return {
        "kind": "long_term",
        "backend": MEMORY_BACKEND,
        "real_paths": {
            "sqlite_checkpointer": f"{MEMORY_DIR}/checkpoints.db",
            "archive_jsonl": f"{MEMORY_DIR}/archive_<thread_id>.jsonl",
            "sqlserver": "checkpoints / writes / chat_archive 表（MEMORY_BACKEND=sqlserver）",
        },
        "sqlite": {
            "db_path": str(db_path),
            "table": "checkpoints",
            "rows": int(total),
            "latest_checkpoint": row[0] if row else None,
            "latest_payload": json.loads(row[1]) if row else None,
        },
        "archive": {
            "path": str(archive_path),
            "lines_written": len(archived),
            "lines_read": len(read_back),
            "roundtrip_ok": read_back == archived,
        },
        "temp_dir": str(tmp_dir),
    }


def memory_report() -> str:
    """输出 Markdown 记忆实测报告（供 interview_demo 直接打印）。"""
    st = short_term_probe()
    lt = long_term_probe()
    lines = [
        "## 记忆机制实测",
        "",
        "### 短期记忆（会话内）",
        "",
        f"- 后端：{st['backend']}",
        f"- 配置：每 {st['config']['COMPACT_EVERY']} 轮触发摘要，压缩后保留最近 {st['config']['KEEP_RECENT']} 轮原文",
        f"- 模拟 {st['turns']} 轮后：消息 {st['message_count']} 条 / {st['total_chars']} 字",
    ]
    if st["compactions"]:
        for c in st["compactions"]:
            saved = 1 - c["after_chars"] / c["before_chars"] if c["before_chars"] else 0
            lines.append(
                f"- 第 {c['at_turn']} 轮触发压缩：{c['before_messages']} 条/{c['before_chars']} 字 "
                f"→ {c['after_messages']} 条/{c['after_chars']} 字（省 {saved:.0%}）"
            )
    else:
        lines.append("- 未触发压缩（轮次未达阈值）")

    lines += [
        "",
        "### 长期记忆（持久化）",
        "",
        f"- 当前后端：`{lt['backend']}`",
        f"- 真实路径：checkpointer `{lt['real_paths']['sqlite_checkpointer']}`；归档 `{lt['real_paths']['archive_jsonl']}`",
        f"- SQLite 实测：表 `{lt['sqlite']['table']}` 写入 {lt['sqlite']['rows']} 条，"
        f"最新 checkpoint `{lt['sqlite']['latest_checkpoint']}`",
        f"- 归档 jsonl 实测：写入 {lt['archive']['lines_written']} 行，读回 {lt['archive']['lines_read']} 行，"
        f"往返一致 = {lt['archive']['roundtrip_ok']}",
        f"- 探针临时目录：`{lt['temp_dir']}`",
        "",
        "结论：短期记忆负责「本轮上下文」，长期记忆分两层——checkpointer 负责可恢复的工作记忆，"
        "append-only 归档负责可回溯的全量原文；摘要压缩只在阈值触发，避免每轮都多烧一次 LLM。",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - 手动演示
    print(memory_report())
