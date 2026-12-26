"""对话记忆三层架构（路线 B）：

  ② 工作记忆 = langgraph SqliteSaver（在 cli.py 注入），持久化、重启不丢、thread_id 隔离
  ① 归档层   = 本模块 append-only jsonl，每轮原文全量落盘，永不删 → 不丢历史、可回溯
  ③ 整理层   = 本模块每满 N 轮读 checkpointer 状态 → LLM 摘要合并同类项 → update_state 替换历史

设计要点：日常响应只走工作记忆（②），归档（①）不参与上下文构造，从机制上控制 token；
整理（③）只在轮次达阈值时触发，压缩后清空被压的原文，避免"摘要+原文"重复注入。
"""

import json
from pathlib import Path

from langchain_core.messages import HumanMessage

from ..config import COMPACT_EVERY, KEEP_RECENT, MEMORY_DIR
from ..llm import make_lite_llm
from ..token_meter import call_context

# 摘要固定挂在消息列表第一条 HumanMessage 上，用此前缀识别，避免混入正常对话
_SUMMARY_PREFIX = "【历史摘要】"

# 独立摘要 LLM：temperature=0 保证稳定，streaming=False 一次拿全文；
# 后台高频低难度任务，走 lite 分级模型降本（未配置 lite_model 时自动回退主模型）
_summary_llm = make_lite_llm(temperature=0.0, streaming=False)

_SUMMARY_PROMPT = """你是对话历史压缩器。把【旧摘要】和【最近对话】合并成一份连贯的新摘要，
保留关键事实、用户偏好、已确认结论，去掉寒暄和重复。只输出摘要正文，不要任何解释。
旧摘要：
{old}
最近对话：
{recent}
新摘要："""


class MemoryStore:
    """归档 + 整理的外挂记忆管理器（工作记忆由 langgraph checkpointer 负责）。"""

    def __init__(self, work_dir: str = MEMORY_DIR):
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _archive_path(self, thread_id: str) -> Path:
        return self.work_dir / f"archive_{thread_id}.jsonl"

    # ---- ① 归档：每轮原文 append-only，永不删除 ----
    def archive_append(self, thread_id: str, role: str, content: str) -> None:
        with self._archive_path(thread_id).open("a", encoding="utf-8") as f:
            f.write(
                json.dumps({"role": role, "content": content}, ensure_ascii=False)
                + "\n"
            )

    def clear_archive(self, thread_id: str) -> None:
        """删除指定会话的归档文件（全量原文），不影响其他会话。"""
        p = self._archive_path(thread_id)
        if p.exists():
            p.unlink()

    def list_archive(self, thread_id: str) -> list[dict]:
        """读取某会话的归档消息（role / content），供 API 返回历史消息用。"""
        p = self._archive_path(thread_id)
        if not p.exists():
            return []
        messages: list[dict] = []
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    messages.append(json.loads(line))
        return messages

    # ---- ③ 整理：轮次达阈值则摘要并写回 checkpointer ----
    def compact_if_needed(self, agent, config: dict, thread_id: str) -> None:
        msgs = agent.get_state(config).values.get("messages", [])
        # 跳过首条历史摘要：它是 HumanMessage 但不是用户真实提问，不能计入轮次
        body = (
            msgs[1:]
            if msgs and str(getattr(msgs[0], "content", "")).startswith(_SUMMARY_PREFIX)
            else msgs
        )
        # 按 human 消息数计轮次（工具调用一轮会产生 4 条消息，不能用条数//2）
        turns = sum(1 for m in body if getattr(m, "type", "") == "human")
        # 需累计 COMPACT_EVERY 轮待压缩对话 + 最近 KEEP_RECENT 轮保留原文才触发，
        # 否则压缩后每来一轮就再次压缩（每次都多调一次摘要 LLM，拖慢收尾）
        if turns < COMPACT_EVERY + KEEP_RECENT:
            return
        self._do_compact(agent, config, msgs, reason="轮次达阈值")

    def finalize(self, agent, config: dict, thread_id: str) -> None:
        """会话结束时整理一次：把剩余 recent 全部压进摘要（长对话结束生成摘要）。"""
        msgs = agent.get_state(config).values.get("messages", [])
        if len(msgs) <= 1:  # 只剩摘要或为空，无需整理
            return
        self._do_compact(agent, config, msgs, reason="会话结束", keep_recent=0)

    def _do_compact(
        self, agent, config, msgs, reason: str, keep_recent: int = KEEP_RECENT
    ) -> None:
        # 剥离已有摘要（固定挂在第一条 HumanMessage）
        old_summary, body = "", msgs
        if msgs and getattr(msgs[0], "content", "").startswith(_SUMMARY_PREFIX):
            old_summary = msgs[0].content[len(_SUMMARY_PREFIX) :]
            body = msgs[1:]
        # 切分：待压缩 vs 保留的最近几轮
        keep_n = keep_recent * 2
        to_compress = body[:-keep_n] if keep_n > 0 else body
        keep = body[-keep_n:] if keep_n > 0 else []
        if not to_compress:
            return
        recent_text = "\n".join(f"{m.type}: {m.content}" for m in to_compress)
        # 摘要压缩归到 compact 场景，便于在 Token 中台区分「用户对话」与「后台压缩」开销
        with call_context(scene="compact"):
            new_summary = _summary_llm.invoke(
                _SUMMARY_PROMPT.format(old=old_summary or "（无）", recent=recent_text)
            ).content.strip()
        # 硬重置：删掉旧 checkpoint 链，用「摘要 + 保留的最近几轮」重建。
        # 不用 RemoveMessage：当 checkpoint 历史与内存消息不一致时，它会引用
        # 不存在的消息 ID，导致后续任何 aget_state 回放整条会话失败
        # （ValueError: Attempting to delete a message with an ID that doesn't exist）。
        thread_id = (config.get("configurable") or {}).get("thread_id", "")
        fresh = {"configurable": {"thread_id": thread_id}}
        new_msgs = [HumanMessage(content=f"{_SUMMARY_PREFIX}{new_summary}")] + list(keep)
        try:
            if thread_id:
                agent.checkpointer.delete_thread(thread_id)
            agent.update_state(fresh, {"messages": new_msgs})
        except Exception as exc:  # noqa: BLE001 硬重置失败退回追加摘要，绝不写坏 checkpoint
            print(f"  [记忆整理] 硬重置失败，退回追加摘要：{exc}", flush=True)
            agent.update_state(
                config, {"messages": [HumanMessage(content=f"{_SUMMARY_PREFIX}{new_summary}")]}
            )
        print(
            f"  [记忆整理] {reason}：摘要约 {len(new_summary)} 字，"
            f"保留最近 {len(keep) // 2} 轮",
            flush=True,
        )
