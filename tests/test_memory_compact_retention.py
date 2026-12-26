"""记忆压缩的信息保证率集成测试（MemoryStore._do_compact / _ensure_retention）。

关注点：
  · 摘要保真 → action=ok，正常写回 checkpoint；
  · 摘要丢数字 → 先打补丁；补丁无效则回退为「不压缩」，绝不写坏 checkpoint；
  · 关闭自检 → 退回旧行为（只看压缩率）；
  · 摘要里写入「可回溯」指针（restorable offloading）；
  · 保真度报告落盘到 retention_log.jsonl；
  · compact_if_needed 轮次不足不触发。
"""

from __future__ import annotations

import json
import sys
import types
from types import SimpleNamespace

import pytest


def _ensure_langchain_messages() -> None:
    """store.py 依赖 langchain_core.messages.HumanMessage；本机未安装时注入最小替身。"""
    try:
        import langchain_core.messages  # noqa: F401

        return
    except ImportError:
        pass

    lc = sys.modules.get("langchain_core")
    if lc is None:
        lc = types.ModuleType("langchain_core")
        sys.modules["langchain_core"] = lc
    if not hasattr(lc, "__path__"):
        lc.__path__ = []

    messages = sys.modules.get("langchain_core.messages") or types.ModuleType(
        "langchain_core.messages"
    )

    class HumanMessage:  # 宽松替身：兼容 content / id 等构造参数
        def __init__(self, content: str = "", **kwargs):
            self.content = content
            self.type = "human"
            for key, value in kwargs.items():
                setattr(self, key, value)

    class AIMessage(HumanMessage):
        def __init__(self, content: str = "", **kwargs):
            super().__init__(content, **kwargs)
            self.type = "ai"

    messages.HumanMessage = HumanMessage
    messages.AIMessage = AIMessage
    lc.messages = messages
    sys.modules["langchain_core.messages"] = messages

    # token_meter.record 依赖 BaseCallbackHandler
    callbacks = sys.modules.get("langchain_core.callbacks") or types.ModuleType(
        "langchain_core.callbacks"
    )
    if not hasattr(callbacks, "BaseCallbackHandler"):
        callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})
    lc.callbacks = callbacks
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_messages()

from meter_kb.config import MEMORY_COMPACT  # noqa: E402
from meter_kb.memory import store as store_mod  # noqa: E402
from meter_kb.memory.store import MemoryStore  # noqa: E402

SUMMARY_PREFIX = "【历史摘要】"

# 含数字 / 编号 / 型号 / 约束 / 结论的对话
HISTORY_HUMAN = (
    "我们确认采用 DTZ1352 型号，准确度等级 0.5S，标准表折算值 1,000 kWh。"
    "故障码 Err-08 表示时钟异常，依据 DL/T 645 规约处理。不得带电拆表。"
)
GOOD_SUMMARY = (
    "## 目标\n解决电表选型与误差判定\n"
    "## 已确认事实\n确认采用 DTZ1352\n"
    "## 关键数字与编号\n1,000 kWh；0.5S；Err-08；DL/T 645\n"
    "## 约束与否定\n不得带电拆表\n"
    "## 未完成与下一步\n无\n"
)
BAD_SUMMARY = "## 目标\n解决电表问题\n## 已确认事实\n选了个型号\n## 关键数字与编号\n无\n"


class _FakeLLM:
    """可控摘要 LLM 替身。"""

    def __init__(self, summary: str):
        self.summary = summary
        self.calls = 0

    def invoke(self, prompt: str):
        self.calls += 1
        return SimpleNamespace(content=self.summary)


class _FakeCheckpointer:
    def __init__(self):
        self.deleted: list[str] = []

    def delete_thread(self, thread_id: str) -> None:
        self.deleted.append(thread_id)


class _FakeAgent:
    """最小可用的 agent 替身：只实现 _do_compact 用到的接口。"""

    def __init__(self, messages: list):
        self._messages = messages
        self.checkpointer = _FakeCheckpointer()
        self.updates: list[dict] = []

    def get_state(self, config: dict):
        return SimpleNamespace(values={"messages": self._messages})

    def update_state(self, config: dict, values: dict) -> None:
        self.updates.append(values)


@pytest.fixture()
def no_redact(monkeypatch):
    """关闭脱敏，避免测试文本被改写导致断言漂移。"""
    monkeypatch.setattr(store_mod, "redact_enabled", lambda: False)


@pytest.fixture()
def store(tmp_path):
    return MemoryStore(str(tmp_path / "memory"))


def _msgs() -> list:
    return [
        SimpleNamespace(type="human", content=HISTORY_HUMAN),
        SimpleNamespace(type="ai", content="好的，已记录 DTZ1352 / 0.5S / Err-08。"),
    ]


# ============================ 保真通过 ============================


def test_good_summary_is_written(store, no_redact, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())
    cfg = {"configurable": {"thread_id": "t-good"}}

    done = store._do_compact(agent, cfg, _msgs(), reason="测试", keep_recent=0)

    assert done is True
    assert len(agent.updates) == 1
    written = agent.updates[0]["messages"][0].content
    assert written.startswith(SUMMARY_PREFIX)
    assert "1,000" in written


def test_good_summary_logs_ok_action(store, no_redact, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())
    store._do_compact(agent, {"configurable": {"thread_id": "t-log"}}, _msgs(), "测试", 0)

    log = store.work_dir / "retention_log.jsonl"
    assert log.exists()
    record = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert record["action"] == "ok"
    assert record["passed"] is True
    assert record["irs"] >= 0.85


# ============================ 保真失败：补丁 / 回退 ============================


def test_bad_summary_falls_back_without_writing_checkpoint(store, no_redact, monkeypatch):
    """摘要丢了全部数字且补丁补不回 → 回退，不写 checkpoint。"""
    monkeypatch.setitem(MEMORY_COMPACT, "fallback_on_fail", True)
    monkeypatch.setitem(MEMORY_COMPACT, "patch_on_fail", False)
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(BAD_SUMMARY))
    agent = _FakeAgent(_msgs())

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-bad"}}, _msgs(), "测试", 0)

    assert done is False
    assert agent.updates == [], "回退时不允许写 checkpoint"
    assert agent.checkpointer.deleted == []


def test_patch_applied_when_it_restores_numbers(store, no_redact, monkeypatch):
    """摘要丢数字但补丁能把关键项补回 → action=patched，仍写回。"""
    monkeypatch.setitem(MEMORY_COMPACT, "patch_on_fail", True)
    monkeypatch.setitem(MEMORY_COMPACT, "fallback_on_fail", True)
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(BAD_SUMMARY))
    agent = _FakeAgent(_msgs())

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-patch"}}, _msgs(), "测试", 0)

    assert done is True
    written = agent.updates[0]["messages"][0].content
    assert "压缩补充" in written
    assert "1000" in written or "1,000" in written


def test_fallback_logged(store, no_redact, monkeypatch):
    monkeypatch.setitem(MEMORY_COMPACT, "patch_on_fail", False)
    monkeypatch.setitem(MEMORY_COMPACT, "fallback_on_fail", True)
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(BAD_SUMMARY))
    agent = _FakeAgent(_msgs())

    store._do_compact(agent, {"configurable": {"thread_id": "t-fb"}}, _msgs(), "测试", 0)

    record = json.loads(
        (store.work_dir / "retention_log.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    )
    assert record["action"] == "fallback"
    assert record["passed"] is False
    assert record["number_retention"] < 1.0


# ============================ 开关行为 ============================


def test_disabled_check_keeps_old_behavior(store, no_redact, monkeypatch):
    """关闭自检时退回旧行为：即使摘要丢数字也照常压缩。"""
    monkeypatch.setitem(MEMORY_COMPACT, "enabled", False)
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(BAD_SUMMARY))
    agent = _FakeAgent(_msgs())

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-off"}}, _msgs(), "测试", 0)

    assert done is True
    assert len(agent.updates) == 1


def test_no_retention_log_when_disabled(store, no_redact, monkeypatch):
    monkeypatch.setitem(MEMORY_COMPACT, "log_enabled", False)
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())

    store._do_compact(agent, {"configurable": {"thread_id": "t-nolog"}}, _msgs(), "测试", 0)

    assert not (store.work_dir / "retention_log.jsonl").exists()


# ============================ 可回溯指针 ============================


def test_summary_contains_traceable_pointer(store, no_redact, monkeypatch):
    """摘要必须写明原文在归档层可回取（restorable offloading）。"""
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())

    store._do_compact(agent, {"configurable": {"thread_id": "t-trace"}}, _msgs(), "测试", 0)

    written = agent.updates[0]["messages"][0].content
    assert "【可回溯】" in written
    assert "t-trace" in written


# ============================ 触发条件 ============================


def test_compact_not_triggered_before_threshold(store, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    called = {"n": 0}

    def _spy(self, agent, config, msgs, reason, keep_recent=2):
        called["n"] += 1
        return True

    monkeypatch.setattr(MemoryStore, "_do_compact", _spy)
    agent = _FakeAgent([SimpleNamespace(type="human", content="短对话")])

    store.compact_if_needed(agent, {"configurable": {"thread_id": "t-short"}}, "t-short")

    assert called["n"] == 0, "轮次不足不应触发压缩"


def test_nothing_to_compress_returns_false(store, no_redact, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent([])

    assert store._do_compact(agent, {"configurable": {"thread_id": "t-empty"}}, [], "测试", 0) is False


# ============================ 硬重置失败兜底 ============================


def test_checkpoint_failure_falls_back_to_append(store, no_redact, monkeypatch):
    """硬重置抛异常时必须退回「追加摘要」，不能把会话写坏。"""
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))

    class _BrokenCheckpointer(_FakeCheckpointer):
        def delete_thread(self, thread_id: str) -> None:
            raise RuntimeError("db locked")

    agent = _FakeAgent(_msgs())
    agent.checkpointer = _BrokenCheckpointer()

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-broken"}}, _msgs(), "测试", 0)

    assert done is True
    assert len(agent.updates) == 1
    assert agent.updates[0]["messages"][0].content.startswith(SUMMARY_PREFIX)


# ============================ 摘要长度上限（防「第二份 transcript」） ============================


def test_cap_summary_truncates_at_sentence_boundary():
    from meter_kb.memory.store import _cap_summary

    text = "第一句内容。第二句内容。第三句内容。第四句内容。"
    capped, hit = _cap_summary(text, 12)
    assert hit is True
    assert len(capped) < len(text)
    assert capped.endswith("【摘要已截断至上限】")
    assert capped.count("。") >= 1, "应在句末截断，不能留半句话"


def test_cap_summary_noop_when_within_limit():
    from meter_kb.memory.store import _cap_summary

    assert _cap_summary("短摘要", 100) == ("短摘要", False)
    assert _cap_summary("短摘要", 0) == ("短摘要", False)


def test_summary_over_cap_is_capped_and_logged(store, no_redact, monkeypatch):
    """摘要超过上限必须截断并留痕，防止「摘要的摘要」无界增长。"""
    monkeypatch.setitem(MEMORY_COMPACT, "summary_max_chars", 600)
    monkeypatch.setattr(
        store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY + "补充说明。" * 400)
    )
    agent = _FakeAgent(_msgs())

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-cap"}}, _msgs(), "测试", 0)

    assert done is True
    written = agent.updates[0]["messages"][0].content
    assert "【摘要已截断至上限】" in written
    record = json.loads(
        (store.work_dir / "retention_log.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    )
    assert record["summary_capped"] is True
    # 上限 600 + 截断标记 + 事后追加的「可回溯」指针（指针在截断之后拼，故略超上限）
    assert record["summary_chars"] <= 700
    assert len(written) <= 700


# ============================ 可观测：延迟 / 失败 / 埋点 ============================


def test_log_records_latency_and_lengths(store, no_redact, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())

    store._do_compact(agent, {"configurable": {"thread_id": "t-obs"}}, _msgs(), "测试", 0)

    record = json.loads(
        (store.work_dir / "retention_log.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    )
    assert record["latency_ms"] is not None and record["latency_ms"] >= 0
    assert record["input_chars"] > 0
    assert record["summary_chars"] > 0
    assert record["summarizer_ok"] is True
    assert record["summary_capped"] is False
    assert record["compress_level"] == "L0_RAW"  # 短历史：分级压缩器应命中 L0


def test_summarizer_failure_logs_and_skips_checkpoint(store, no_redact, monkeypatch):
    """摘要 LLM 抛异常：记 summarizer_failed、不写 checkpoint、不抛给上层。"""

    class _Boom:
        def invoke(self, prompt: str):
            raise RuntimeError("boom")

    monkeypatch.setattr(store_mod, "_summary_llm", _Boom())
    agent = _FakeAgent(_msgs())

    done = store._do_compact(agent, {"configurable": {"thread_id": "t-fail"}}, _msgs(), "测试", 0)

    assert done is False
    assert agent.updates == []
    record = json.loads(
        (store.work_dir / "retention_log.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    )
    assert record["action"] == "summarizer_failed"
    assert record["summarizer_ok"] is False
    assert record["latency_ms"] is not None


def test_observe_compaction_is_called(store, no_redact, monkeypatch):
    """压缩必须打 Prometheus 埋点（次数 / 层级 / 延迟 / IRS）。"""
    calls: list[dict] = []
    monkeypatch.setattr(store_mod, "observe_compaction", lambda **kw: calls.append(kw))
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM(GOOD_SUMMARY))
    agent = _FakeAgent(_msgs())

    store._do_compact(agent, {"configurable": {"thread_id": "t-metric"}}, _msgs(), "测试", 0)

    assert calls, "observe_compaction 未被调用"
    assert calls[0]["action"] == "ok"
    assert calls[0]["level"] == "L0_RAW"
    assert calls[0]["irs"] is not None
