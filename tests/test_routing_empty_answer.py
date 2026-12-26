"""测试 services.routing 的空回答兜底：空白分片不得被当成有效输出。

背景（实测 bug）：deep 模式问「DTZ1352 的额定电压」，Agent 打满工具预算后只吐出
空白分片，``answer_parts`` 长度增加但拼接结果 strip 后为空。旧判据
``len(answer_parts) > mark`` 误判为"已有输出"，跳过知识库直答兜底，
前端气泡最终显示「（无回答内容）」。

ai-service 不在 pytest 的 pythonpath 里，这里自行 sys.path.insert，
并用最小替身替换重依赖（app_state / schemas / agent_stream / rag_direct）。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AI_SERVICE_DIR = ROOT / "meter-kb-platform" / "ai-service"
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))


def _install(name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _bootstrap() -> None:
    """注入最小替身，让 services.routing 可以脱离 Milvus / LLM / FastAPI 导入。"""
    if "app_state" not in sys.modules:
        _install("app_state", state=types.SimpleNamespace(index=None, agents={}))
    if "schemas" not in sys.modules:
        _install("schemas", ChatRequest=object)
    # services.agent_stream / services.rag_direct 依赖 langchain_core，测试里不需要真实实现
    if "services" not in sys.modules:
        pkg = _install("services")
        pkg.__path__ = [str(AI_SERVICE_DIR / "services")]
    if "services.agent_stream" not in sys.modules:
        _install("services.agent_stream", agent_events=lambda *a, **k: iter(()))
    if "services.rag_direct" not in sys.modules:
        _install("services.rag_direct", rag_events=lambda *a, **k: iter(()))


_bootstrap()

from services import routing  # noqa: E402


@pytest.fixture
def req():
    """最小 ChatRequest 替身：只提供兜底分支用到的字段。"""
    return types.SimpleNamespace(
        question="DTZ1352 的额定电压是多少",
        mode="deep",
        thread_id="t-1",
        user_id="u-1",
        username="tester",
        role="ADMIN",
        department="研发",
        attachments=None,
        model_copy=lambda update=None, **_: req,
    )


def test_has_visible_text_ignores_blank_chunks():
    """空白 / 换行 / 空串都不算可见输出。"""
    assert routing._has_visible_text([" "], 0) is False
    assert routing._has_visible_text(["\n", "\t"], 0) is False
    assert routing._has_visible_text(["", ""], 0) is False
    assert routing._has_visible_text(["已有答案", " "], 0) is True


def test_has_visible_text_respects_mark():
    """mark 之前的既有内容不算本轮输出。"""
    parts = ["上一轮的回答"]
    assert routing._has_visible_text(parts, len(parts)) is False
    parts.append("本轮回答")
    assert routing._has_visible_text(parts, 1) is True


def test_agent_with_fallback_retries_when_only_blank(monkeypatch, req):
    """Agent 只吐空白分片时，必须回退知识库直答，不能让用户看到空白。"""

    def _agent(_req, _mode, parts, _domain_out, _skill=None):
        parts.append("   ")  # 模拟打满工具预算后只吐空白分片
        return iter([{"type": "delta", "content": "   "}])

    def _rag(_q, _nodes, parts):
        parts.append("额定电压 220V（回退直答）")
        return iter([{"type": "delta", "content": "额定电压 220V（回退直答）"}])

    monkeypatch.setattr(routing, "agent_events", _agent)
    monkeypatch.setattr(routing, "_retrieve_nodes", lambda q: [object()])
    monkeypatch.setattr(routing, "rag_events", _rag)
    answer_parts: list[str] = []
    events = list(routing._agent_with_fallback(req, "deep", answer_parts, domain_out=False))

    text = "".join(answer_parts).strip()
    assert text, "空白输出必须触发兜底"
    assert "回退直答" in text
    assert any(e.get("type") == "route" for e in events)


def test_agent_with_fallback_keeps_real_answer(monkeypatch, req):
    """Agent 有真实输出时不走兜底，避免重复回答。"""

    def _agent(_req, _mode, parts, _domain_out, _skill=None):
        parts.append("额定电压 220V")
        return iter([{"type": "delta", "content": "额定电压 220V"}])

    called = {"rag": False}

    def _rag(*a, **k):
        called["rag"] = True
        return iter(())

    monkeypatch.setattr(routing, "agent_events", _agent)
    monkeypatch.setattr(routing, "rag_events", _rag)
    answer_parts: list[str] = []
    list(routing._agent_with_fallback(req, "deep", answer_parts, domain_out=False))

    assert "".join(answer_parts).strip() == "额定电压 220V"
    assert called["rag"] is False


def test_agent_with_fallback_domain_out_hint(monkeypatch, req):
    """域外问题无输出时给明确提示，而不是空白。"""
    monkeypatch.setattr(routing, "agent_events", lambda *a, **k: iter(()))
    answer_parts: list[str] = []
    list(routing._agent_with_fallback(req, "fast", answer_parts, domain_out=True))

    text = "".join(answer_parts)
    assert "联网检索没有返回可用结果" in text


def test_multiagent_with_fallback_retries_when_only_blank(monkeypatch, req):
    """多 Agent 只吐空白时回退单 Agent，而不是直接结束。"""

    def _fallback(parts):
        parts.append("单 Agent 兜底回答")
        return iter([{"type": "delta", "content": "单 Agent 兜底回答"}])

    monkeypatch.setattr(
        routing,
        "_multiagent_events",
        lambda *a, **k: iter([{"type": "delta", "content": "\n "}]),
    )
    monkeypatch.setattr(
        routing,
        "_agent_with_fallback",
        lambda req, mode, parts, domain_out=False, skill=None: _fallback(parts),
    )
    answer_parts: list[str] = []
    events = list(routing._multiagent_with_fallback(req, answer_parts))

    assert any(e.get("type") == "route" and e.get("path") == "single" for e in events)
    assert "".join(answer_parts).strip() == "单 Agent 兜底回答"
