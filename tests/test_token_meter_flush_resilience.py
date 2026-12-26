"""计量落库线程容错回归（P0）。

覆盖两条不变量：
  1. 单次入库异常不得让后台落库线程永久退出（线程必须存活、继续消费）；
  2. 写库失败时已出队的数据要尽量回到队列头部，下次落库不丢。

langchain_core 是运行期重依赖，测试环境未安装，这里注入最小替身后再导入
record 模块（与 test_cost_control.py 处理 langgraph 的方式一致）。
"""

from __future__ import annotations

import sys
import time
import types

import pytest


def _ensure_langchain_core() -> None:
    try:
        import langchain_core.callbacks  # noqa: F401

        return
    except ImportError:
        pass

    langchain_core = types.ModuleType("langchain_core")
    langchain_core.__path__ = []
    callbacks = types.ModuleType("langchain_core.callbacks")

    class BaseCallbackHandler:
        pass

    callbacks.BaseCallbackHandler = BaseCallbackHandler
    langchain_core.callbacks = callbacks
    sys.modules["langchain_core"] = langchain_core
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_core()

from meter_kb.token_meter import record  # noqa: E402

_REAL_DRAIN = record.drain


def _park_flush(*_args, **_kwargs):
    """让遗留的后台线程空转，不再消费队列（避免污染后续用例）。"""
    while True:
        time.sleep(3600)


def _row(scene: str) -> dict:
    return {
        "ts": time.time(),
        "user_id": "u1",
        "scene": scene,
        "prompt_tokens": 1,
        "completion_tokens": 1,
        "total_tokens": 2,
    }


@pytest.fixture(autouse=True)
def reset_meter_state():
    """重置 record 模块级单例（_store/_queue/_flush_thread），隔离用例。"""

    def _reset() -> None:
        record._store = None
        record._queue = None
        record._flush_thread = None
        record._dropped = 0

    record.drain = _REAL_DRAIN
    _reset()
    yield
    thread = record._flush_thread
    if thread is not None and thread.is_alive():
        record.drain = _park_flush  # 下一轮循环即空转
        thread.join(timeout=0.2)
    _reset()


def test_drain_survives_insert_failure_and_requeues(tmp_path, monkeypatch):
    """insert_many 首次抛异常：drain 不抛、返回 0，且数据不丢。"""
    store = record.configure(
        db_path=str(tmp_path / "tokens.db"),
        queue_size=16,
        flush_interval=3600,  # 测试内不触发后台落库，避免与手动 drain 竞争
        flush_batch=2,
    )
    real_insert = store.insert_many
    attempts: list[int] = []

    def flaky_insert(rows):
        rows = list(rows)
        attempts.append(len(rows))
        if len(attempts) == 1:
            raise RuntimeError("db unavailable")
        return real_insert(rows)

    monkeypatch.setattr(store, "insert_many", flaky_insert)
    record._enqueue(_row("chat"))
    record._enqueue(_row("chat"))

    assert record.drain() == 0  # 首次失败：不抛异常，返回 0
    assert record.drain() == 2  # 数据回到队列头部，第二次写入成功
    assert len(store.records()) == 2


def test_flush_thread_survives_repeated_insert_failures(tmp_path, monkeypatch):
    """insert_many 持续抛异常：后台线程仍存活，不静默退出。"""

    def boom(_rows):
        raise RuntimeError("db down")

    store = record.configure(
        db_path=str(tmp_path / "tokens_loop.db"),
        queue_size=64,
        flush_interval=0.01,
        flush_batch=8,
    )
    monkeypatch.setattr(store, "insert_many", boom)
    record._enqueue(_row("chat"))

    time.sleep(0.2)
    assert record._flush_thread is not None
    assert record._flush_thread.is_alive()
