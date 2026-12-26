"""记忆压缩回归：硬重置替代 RemoveMessage，避免写坏 checkpoint 链。

背景：旧实现用 `RemoveMessage(id=m.id)` 删除全部旧消息。当 checkpoint 历史与
内存消息不一致时，它会引用不存在的消息 ID，导致后续任何 aget_state 回放整条
会话失败（ValueError: Attempting to delete a message with an ID that doesn't exist）。
现改为「删除旧 checkpoint 链 + 用摘要与最近几轮重建」，并在失败时退回追加摘要。

依赖 langchain_core（本机未安装），容器内可真实执行。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("langchain_core.messages")

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from meter_kb.memory import store as store_mod  # noqa: E402
from meter_kb.memory.store import MemoryStore  # noqa: E402


class _FakeCheckpointer:
    def __init__(self, fail: bool = False):
        self.deleted: list[str] = []
        self.fail = fail

    def delete_thread(self, thread_id: str) -> None:
        if self.fail:
            raise RuntimeError("delete failed")
        self.deleted.append(thread_id)


class _FakeAgent:
    def __init__(self, msgs, checkpointer):
        self.checkpointer = checkpointer
        self._msgs = msgs
        self.updates: list[tuple[dict, dict]] = []

    def get_state(self, config):
        return SimpleNamespace(values={"messages": self._msgs})

    def update_state(self, config, patch):
        self.updates.append((config, patch))


class _FakeLLM:
    def invoke(self, prompt):
        return SimpleNamespace(content="压缩后的摘要")


def _msgs(n: int = 6):
    out = []
    for i in range(n):
        out.append(HumanMessage(content=f"q{i}", id=f"h{i}"))
        out.append(AIMessage(content=f"a{i}", id=f"a{i}"))
    return out


@pytest.fixture
def store(tmp_path):
    return MemoryStore(str(tmp_path))


def test_compact_hard_resets_thread_and_keeps_recent(store, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM())
    cp = _FakeCheckpointer()
    msgs = _msgs(6)
    agent = _FakeAgent(msgs, cp)
    config = {"configurable": {"thread_id": "t1"}}

    store._do_compact(agent, config, msgs, reason="测试", keep_recent=1)

    assert cp.deleted == ["t1"]
    assert len(agent.updates) == 1
    cfg, patch = agent.updates[0]
    assert cfg == {"configurable": {"thread_id": "t1"}}
    written = patch["messages"]
    # 摘要 + 最近 1 轮（2 条）：_msgs(6) 共 12 条，最后 2 条即第 6 轮 h5 / a5
    assert len(written) == 3
    assert written[0].content.startswith("【历史摘要】")
    assert [m.id for m in written[1:]] == ["h5", "a5"]


def test_compact_falls_back_to_append_when_reset_fails(store, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM())
    cp = _FakeCheckpointer(fail=True)
    msgs = _msgs(6)
    agent = _FakeAgent(msgs, cp)
    config = {"configurable": {"thread_id": "t1"}}

    store._do_compact(agent, config, msgs, reason="测试", keep_recent=1)

    # 硬重置失败 → 退回「只追加摘要」，绝不写坏 checkpoint
    assert len(agent.updates) == 1
    cfg, patch = agent.updates[0]
    assert cfg == config
    assert len(patch["messages"]) == 1
    assert patch["messages"][0].content.startswith("【历史摘要】")


def test_compact_skips_when_nothing_to_compress(store, monkeypatch):
    monkeypatch.setattr(store_mod, "_summary_llm", _FakeLLM())
    cp = _FakeCheckpointer()
    msgs = _msgs(2)
    agent = _FakeAgent(msgs, cp)
    config = {"configurable": {"thread_id": "t1"}}

    store._do_compact(agent, config, msgs, reason="测试", keep_recent=5)

    assert cp.deleted == []
    assert agent.updates == []
