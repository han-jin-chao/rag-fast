"""对话记忆三层架构（路线 B）：

  ② 工作记忆 = langgraph SqliteSaver（在 cli.py 注入），持久化、重启不丢、thread_id 隔离
  ① 归档层   = 本模块 append-only jsonl，每轮原文全量落盘，永不删 → 不丢历史、可回溯
  ③ 整理层   = 本模块每满 N 轮读 checkpointer 状态 → LLM 摘要合并同类项 → update_state 替换历史

设计要点：日常响应只走工作记忆（②），归档（①）不参与上下文构造，从机制上控制 token；
整理（③）只在轮次达阈值时触发，压缩后清空被压的原文，避免"摘要+原文"重复注入。

## 压缩为什么必须做「信息保证率」自检

滚动摘要（rolling summary）是工业界默认做法（Claude Code / Anthropic compaction 同思路），
但它有公认缺陷：**摘要的摘要只是"转述的转述"，精确数字与条款措辞最先被侵蚀**。
本项目对话里大量出现故障码（Err-08）、规约号（DL/T 645）、准确度等级（0.5S）、
型号（DTZ1352）与阈值数字——一旦压缩丢失，后续回答会张冠李戴且用户难以察觉。

因此本模块在压缩后强制做三件事（见 meter_kb/memory/retention.py）：
  ① 用确定性规则抽取 5 类关键信息（数字 / 编号 / 型号 / 约束 / 结论）；
  ② 逐项核对摘要是否保留，算信息保证率 IRS（recall 口径）+ 编造率（precision 口径）；
  ③ 不达标先追加「缺失关键信息」补丁块，仍不达标则**回退为不压缩**（宁可多花 token）。

同时写入「可回溯」指针：原文仍在归档层，模型知道可以去取（restorable offloading）。
"""

import json
import time
from pathlib import Path

from langchain_core.messages import HumanMessage

from ..config import COMPACT_EVERY, KEEP_RECENT, MEMORY_COMPACT, MEMORY_DIR
from ..context_compressor import compress_history
from ..llm import make_lite_llm
from ..observability import observe_compaction
from ..token_meter import call_context
from .redact import redact_enabled, redact_text
from .retention import build_missing_patch, extract_key_items, score_retention

# 摘要固定挂在消息列表第一条 HumanMessage 上，用此前缀识别，避免混入正常对话
_SUMMARY_PREFIX = "【历史摘要】"


def _cap_summary(text: str, limit: int) -> tuple[str, bool]:
    """给摘要设长度上限，防止「摘要的摘要」无界增长退化成第二份 transcript。

    超长时在句末 / 行末截断（避免半句话），并追加一行显式标记，
    让「摘要被截断过」这件事在上下文里可见，而不是静默丢信息。

    :return: (摘要, 是否发生截断)
    """
    text = text or ""
    limit = int(limit)
    if limit <= 0 or len(text) <= limit:
        return text, False
    cut = text[:limit]
    for sep in ("\n", "。", "；", "！", "？"):
        pos = cut.rfind(sep)
        # 只在截断点后半段找分隔符，否则会把摘要砍到几乎为空
        if pos >= limit * 0.5:
            cut = cut[: pos + 1]
            break
    return cut.rstrip() + "\n【摘要已截断至上限】", True

# 独立摘要 LLM：temperature=0 保证稳定，streaming=False 一次拿全文；
# 后台高频低难度任务，走 lite 分级模型降本（未配置 lite_model 时自动回退主模型）
_summary_llm = make_lite_llm(temperature=0.0, streaming=False)

# 结构化摘要：分区输出，避免「自由散文式摘要」把数字和编号融化掉。
# 硬性要求里点名「不得改写/取整/省略单位」，是因为 lite 模型倾向把 1,000 写成 1000 或「约一千」。
_SUMMARY_PROMPT = """你是对话历史压缩器。把【旧摘要】和【最近对话】合并成一份新的结构化摘要。

硬性要求：
1. 逐分区输出，不要自由散文；没有内容的分区写「无」。
2. 【关键数字与编号】必须逐字保留原文的数字、故障码、规约号、准确度等级、型号，
   不得改写、不得取整、不得省略单位（如 1,000 kWh、Err-08、DL/T 645、0.5S、DTZ1352）。
   **不要收录轮次编号与序号**（如「第3轮」「第5条」）——它们不是业务数字，收录会淹没真正的关键值。
3. 【约束与否定】原样保留禁止与限制（不得/必须/只/不能）。
4. 只保留对后续回答有用的事实与结论，去掉寒暄、重复与过程性描述。
5. 不要编造原文没有的数字或编号。

输出格式：
## 目标
（用户在解决什么问题）
## 已确认事实
（双方确认过的结论）
## 关键数字与编号
（逐字保留）
## 约束与否定
（原样保留）
## 未完成与下一步
（还差什么、接下来做什么）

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
        if redact_enabled():  # 落盘前脱敏：手机号 / 身份证 / 密钥掩码，防 PII 长期留档
            content = redact_text(content)
        with self._archive_path(thread_id).open("a", encoding="utf-8") as f:
            f.write(
                json.dumps({"role": role, "content": content}, ensure_ascii=False) + "\n"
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
                    msg = json.loads(line)
                    # 读取兜底：历史存量数据可能仍有明文，返回前再脱敏一次
                    if redact_enabled() and isinstance(msg.get("content"), str):
                        msg["content"] = redact_text(msg["content"])
                    messages.append(msg)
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
    ) -> bool:
        """把旧对话压成结构化摘要并写回 checkpointer。

        :return: 是否真正完成压缩（回退时 False，便于区分「没触发」与「压缩失败」）
        """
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
            return False
        recent_text = "\n".join(f"{m.type}: {m.content}" for m in to_compress)
        if redact_enabled():  # 送摘要 LLM 前脱敏：避免 PII 被喂给模型、进摘要
            recent_text = redact_text(recent_text)

        # ---- 先走分级压缩器 L0~L5（确定性、无损优先），再交给 LLM 做语义摘要 ----
        # L0 原样 / L1 清洗 / L2 按完整消息组保留最近轮次 / L3 抽取式摘要 /
        # L4 原文落盘换 cache_id / L5 子 Agent 建议 + 硬截断。
        # 这一步把「输入」先压到预算内，LLM 摘要只负责语义归纳（不负责裁剪），
        # 因此摘要不会漏掉被裁掉的消息——被裁掉的部分本来就已经超预算。
        pre = compress_history(recent_text)
        summary_input = pre["text"] or recent_text

        # 摘要压缩归到 compact 场景，便于在 Token 中台区分「用户对话」与「后台压缩」开销
        # 同时计时：summarizer 延迟与失败率是 compaction 的核心可观测项
        t0 = time.monotonic()
        try:
            with call_context(scene="compact"):
                new_summary = _summary_llm.invoke(
                    _SUMMARY_PROMPT.format(old=old_summary or "（无）", recent=summary_input)
                ).content.strip()
        except Exception as exc:  # noqa: BLE001 摘要失败绝不写坏 checkpoint
            self._log_retention(
                config,
                reason,
                None,
                "summarizer_failed",
                len(to_compress),
                pre,
                latency_ms=(time.monotonic() - t0) * 1000,
                input_chars=len(summary_input),
                summarizer_ok=False,
            )
            print(f"  [记忆整理] 摘要 LLM 失败，本批不压缩：{exc}", flush=True)
            return False
        latency_ms = (time.monotonic() - t0) * 1000

        # 摘要长度上限：先截断再自检，保证 IRS 衡量的是「真正会被写回的那份摘要」
        new_summary, summary_capped = _cap_summary(
            new_summary, int(MEMORY_COMPACT.get("summary_max_chars", 4000))
        )

        # ---- 信息保证率自检：以**原始**历史为基准，被 L0~L5 裁掉的信息也不能算"已保留" ----
        report, new_summary, action = self._ensure_retention(recent_text, new_summary, pre)
        if action == "fallback":
            print(
                f"  [记忆整理] 信息保证率不足（IRS={report.irs:.2f}），"
                f"本批不压缩，保留原文：{reason}",
                flush=True,
            )
            self._log_retention(
                config,
                reason,
                report,
                action,
                len(to_compress),
                pre,
                latency_ms=latency_ms,
                input_chars=len(summary_input),
                summary_chars=len(new_summary),
                summary_capped=summary_capped,
            )
            return False

        thread_id = (config.get("configurable") or {}).get("thread_id", "")
        # 可回溯指针：restorable offloading 的关键——原文仍在归档层，可按线程回取
        if thread_id:
            new_summary += (
                f"\n\n【可回溯】本摘要覆盖 {len(to_compress)} 条原始消息，"
                f"原文保存在会话 {thread_id} 的归档中，可按需回取。"
            )

        # 硬重置：删掉旧 checkpoint 链，用「摘要 + 保留的最近几轮」重建。
        # 不用 RemoveMessage：当 checkpoint 历史与内存消息不一致时，它会引用
        # 不存在的消息 ID，导致后续任何 aget_state 回放整条会话失败
        # （ValueError: Attempting to delete a message with an ID that doesn't exist）。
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
        self._log_retention(
            config,
            reason,
            report,
            action,
            len(to_compress),
            pre,
            latency_ms=latency_ms,
            input_chars=len(summary_input),
            summary_chars=len(new_summary),
            summary_capped=summary_capped,
        )
        print(
            f"  [记忆整理] {reason}：摘要约 {len(new_summary)} 字，"
            f"保留最近 {len(keep) // 2} 轮，"
            f"分级压缩 {pre['level']}（{pre['original_chars']}→{pre['compressed_chars']}），"
            f"信息保证率 {report.irs:.2f}（{action}），"
            f"摘要 LLM {latency_ms:.0f}ms",
            flush=True,
        )
        return True

    # ---- 信息保证率：打补丁 / 回退 ----
    def _ensure_retention(
        self, original: str, summary: str, pre: dict | None = None
    ) -> tuple[object, str, str]:
        """按信息保证率决定是否打补丁 / 回退。

        :param pre: L0~L5 预压缩结果。若其中带 cache_id，说明被裁掉的部分已落盘可回取
                    （restorable offloading），此时以「实际送进 LLM 的文本」为基准做严格校验，
                    同时另记 strict_retention 供看板观察——避免"裁剪"被误判成"丢失"。
        :return: (report, 最终摘要, action)，action ∈ ok / patched / fallback
        """
        min_ret = float(MEMORY_COMPACT.get("min_retention", 0.85))
        num_req = float(MEMORY_COMPACT.get("number_required", 1.0))

        # 基准：有缓存 → 送进 LLM 的文本；无缓存 → 原始全文（最严格）
        baseline = original
        if pre and pre.get("cache_id"):
            baseline = pre.get("text") or original

        if not MEMORY_COMPACT.get("enabled", True):
            return (
                score_retention(baseline, summary, min_retention=0.0, number_required=0.0),
                summary,
                "ok",
            )

        report = score_retention(
            baseline, summary, min_retention=min_ret, number_required=num_req
        )
        # 另记"以原始全文为基准"的严格分数，便于观察裁剪到底丢了多少
        if baseline != original:
            strict = score_retention(
                original, summary, min_retention=min_ret, number_required=num_req
            )
            report.strict_irs = strict.irs
            report.strict_retention = strict.retention
        if report.passed:
            return report, summary, "ok"

        # ① 追加「缺失关键信息」补丁块：不丢原文，只补摘要缺口
        if MEMORY_COMPACT.get("patch_on_fail", True):
            patch = build_missing_patch(report, extract_key_items(baseline))
            if patch:
                patched = summary + patch
                report2 = score_retention(
                    baseline, patched, min_retention=min_ret, number_required=num_req
                )
                if report2.passed:
                    return report2, patched, "patched"
                if report2.irs > report.irs:
                    report2.reasons = list(report2.reasons) + ["补丁后仍未达门槛"]
                    if not MEMORY_COMPACT.get("fallback_on_fail", True):
                        return report2, patched, "patched"

        # ② 回退：本批不压缩，保留原文（宁可多花 token 也不丢关键信息）
        if MEMORY_COMPACT.get("fallback_on_fail", True):
            return report, summary, "fallback"
        return report, summary, "ok"

    def _log_retention(
        self,
        config: dict,
        reason: str,
        report,
        action: str,
        compressed_msgs: int,
        pre: dict | None = None,
        *,
        latency_ms: float | None = None,
        input_chars: int = 0,
        summary_chars: int = 0,
        summary_capped: bool = False,
        summarizer_ok: bool = True,
    ) -> None:
        """把每次压缩的保真度报告落盘，供看板与回归分析。

        :param report: 保真度报告；摘要 LLM 失败时为 None（此时 action=summarizer_failed）。
        """
        if not MEMORY_COMPACT.get("log_enabled", True):
            return
        try:
            thread_id = (config.get("configurable") or {}).get("thread_id", "")
            record = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "thread_id": thread_id,
                "reason": reason,
                "action": action,
                "compressed_msgs": compressed_msgs,
                # L0~L5 分级压缩的实际命中层级与压缩比（可观测）
                "compress_level": (pre or {}).get("level", ""),
                "compress_ratio": (pre or {}).get("ratio", 0.0),
                "compress_notes": (pre or {}).get("notes", []),
                # 摘要 LLM：延迟 / 失败 / 输入输出长度（锯齿与「第二份 transcript」告警）
                "latency_ms": None if latency_ms is None else round(latency_ms, 1),
                "input_chars": input_chars,
                "summary_chars": summary_chars,
                "summary_capped": summary_capped,
                "summarizer_ok": summarizer_ok,
                **(report.to_dict() if report is not None else {}),
            }
            with (self.work_dir / "retention_log.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            observe_compaction(
                action=action,
                level=(pre or {}).get("level", ""),
                latency_ms=latency_ms,
                input_chars=input_chars,
                summary_chars=summary_chars,
                irs=None if report is None else report.irs,
            )
        except Exception:  # noqa: BLE001 观测失败不影响压缩
            pass
