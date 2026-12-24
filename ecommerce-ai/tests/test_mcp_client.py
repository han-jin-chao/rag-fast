"""ecom_kb.mcp_client 降级路径测试（不连接真实 MCP Server）。

覆盖：
  · connection()：stdio / streamable_http 两种传输，缺 MCP_URL 时抛错；
  · connect()：MCP_ENABLED=false 直接返回空；连接抛异常时降级为空工具 + 记录 lastError；
  · _wrap()：本地兜底映射生效、调用失败计数 fallbacks/errors、_extract_text 三种返回形态；
  · status()：结构完整；
  · _serialize_server_info：model_dump 可用 / 不可用两种形态。

全程用 monkeypatch 替换 MultiServerMCPClient，不启动子进程、不访问网络。
"""

from __future__ import annotations

import asyncio

import pytest

import ecom_kb.mcp_client as mcp_client


class _FakeTool:
    """最小 MCP 工具替身：记录入参，可配置返回或抛错。"""

    def __init__(self, name="query_product", description="desc", result=None, error=None):
        self.name = name
        self.description = description
        self.args_schema = None
        self._result = result
        self._error = error
        self.calls = []

    async def ainvoke(self, payload):
        self.calls.append(payload)
        if self._error:
            raise self._error
        return self._result


class _FakeClient:
    """MultiServerMCPClient 替身：可配置工具与异常。"""

    def __init__(self, servers):
        self.servers = servers
        self.tools = []
        self.info = None
        self.error = None

    async def get_tools(self):
        if self.error:
            raise self.error
        return self.tools

    async def get_server_info(self):
        return self.info


@pytest.fixture
def patched(monkeypatch):
    """把 MultiServerMCPClient 换成假实现，并返回可控的工厂。"""
    state = {"client": _FakeClient({})}

    def factory(servers):
        state["client"].servers = servers
        return state["client"]

    monkeypatch.setattr(mcp_client, "MultiServerMCPClient", factory)
    return state


# ---------------------------- connection ---------------------------- #
def test_connection_stdio_default():
    mgr = mcp_client.MCPManager()
    mgr.transport = "stdio"
    conn = mgr.connection()
    assert conn["transport"] == "stdio"
    assert "command" in conn and isinstance(conn["args"], list)


def test_connection_streamable_http(monkeypatch):
    monkeypatch.setattr(mcp_client, "MCP_URL", "http://mcp:8766/mcp")
    mgr = mcp_client.MCPManager()
    mgr.transport = "streamable_http"
    assert mgr.connection() == {"transport": "streamable_http", "url": "http://mcp:8766/mcp"}


def test_connection_streamable_http_requires_url(monkeypatch):
    monkeypatch.setattr(mcp_client, "MCP_URL", "")
    mgr = mcp_client.MCPManager()
    mgr.transport = "streamable_http"
    with pytest.raises(RuntimeError):
        mgr.connection()


# ---------------------------- connect ---------------------------- #
def test_connect_disabled_returns_empty():
    mgr = mcp_client.MCPManager()
    mgr.enabled = False
    assert asyncio.run(mgr.connect()) == []
    assert mgr.last_error == "MCP_ENABLED=false"


def test_connect_success_wraps_tools(patched, monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK", {})
    patched["client"].tools = [_FakeTool("t1"), _FakeTool("t2")]
    mgr = mcp_client.MCPManager()
    mgr.enabled = True
    mgr.transport = "stdio"
    tools = asyncio.run(mgr.connect())
    assert [t.name for t in tools] == ["t1", "t2"]
    assert mgr.connected is True and mgr.last_error is None
    assert mgr.loaded_at


def test_connect_failure_degrades(patched):
    patched["client"].error = RuntimeError("boom")
    mgr = mcp_client.MCPManager()
    mgr.enabled = True
    mgr.transport = "stdio"
    assert asyncio.run(mgr.connect()) == []
    assert mgr.connected is False
    assert "RuntimeError" in mgr.last_error


def test_connect_serializes_server_info(patched, monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK", {})

    class _Info:
        def model_dump(self, mode="json"):
            return {"name": "srv"}

    patched["client"].tools = [_FakeTool("t1")]
    patched["client"].info = {"ecom-tools": _Info()}
    mgr = mcp_client.MCPManager()
    mgr.enabled = True
    mgr.transport = "stdio"
    asyncio.run(mgr.connect())
    assert mgr.server_info == {"ecom-tools": {"name": "srv"}}


def test_serialize_server_info_fallback():
    class _NoDump:
        instructions = "hello"

    out = mcp_client._serialize_server_info({"srv": _NoDump()})
    assert out == {"srv": {"instructions": "hello"}}
    assert mcp_client._serialize_server_info(None) == {}


# ---------------------------- _wrap 兜底 ---------------------------- #
def test_wrap_uses_local_fallback_on_error(monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK",
                        {"query_product": lambda a: f"fallback:{a.get('model')}"})
    mgr = mcp_client.MCPManager()
    tool = _FakeTool("query_product", error=RuntimeError("mcp down"))
    wrapped = mgr._wrap(tool)
    text, artifact = asyncio.run(wrapped.coroutine({"model": "DTZ1352"}))
    assert text == "fallback:DTZ1352"
    assert artifact["content"] == text
    assert mgr.metrics["calls"] == 1
    assert mgr.metrics["errors"] == 1
    assert mgr.metrics["fallbacks"] == 1


def test_wrap_passes_through_without_fallback(monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK", {})
    mgr = mcp_client.MCPManager()
    tool = _FakeTool("unknown_tool")
    assert mgr._wrap(tool) is tool


def test_wrap_success_counts_latency(monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK",
                        {"query_product": lambda a: "never"})
    mgr = mcp_client.MCPManager()
    tool = _FakeTool("query_product", result=[{"type": "text", "text": "OK"}])
    wrapped = mgr._wrap(tool)
    text, _ = asyncio.run(wrapped.coroutine({"model": "DTZ1352"}))
    assert text == "OK"
    assert mgr.metrics["calls"] == 1
    assert mgr.metrics["errors"] == 0
    assert tool.calls == [{"model": "DTZ1352"}]


def test_wrap_uses_kwargs_when_no_positional_dict(monkeypatch):
    monkeypatch.setattr(mcp_client, "LOCAL_FALLBACK",
                        {"query_product": lambda a: "fb"})
    mgr = mcp_client.MCPManager()
    tool = _FakeTool("query_product", error=RuntimeError("x"))
    wrapped = mgr._wrap(tool)
    asyncio.run(wrapped.coroutine(model="DTZ1352"))
    assert tool.calls == [{"model": "DTZ1352"}]  # payload 取自 kwargs
    assert mgr.metrics["fallbacks"] == 1


def test_extract_text_variants():
    # 通过 _wrap 内部闭包间接验证 _extract_text 的三种返回形态
    for result, expected in (
        ([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}], "ab"),
        (("tuple-text", {"x": 1}), "tuple-text"),
        ("plain", "plain"),
    ):
        mgr = mcp_client.MCPManager()
        tool = _FakeTool("query_product", result=result)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(mcp_client, "LOCAL_FALLBACK", {"query_product": lambda a: "fb"})
            wrapped = mgr._wrap(tool)
            text, _ = asyncio.run(wrapped.coroutine({"model": "m"}))
        assert text == expected


# ---------------------------- status / health ---------------------------- #
def test_status_structure():
    mgr = mcp_client.MCPManager()
    status = mgr.status()
    assert set(status) >= {"enabled", "transport", "connected", "server", "tools",
                           "toolDetails", "loadedAt", "lastError", "metrics", "serverInfo"}
    assert status["toolDetails"] == []
    assert status["metrics"]["calls"] == 0


def test_tool_names_property():
    mgr = mcp_client.MCPManager()
    mgr.tools = [_FakeTool("a"), _FakeTool("b")]
    assert mgr.tool_names == ["a", "b"]


def test_health_disabled():
    mgr = mcp_client.MCPManager()
    mgr.enabled = False
    assert asyncio.run(mgr.health()) == {"enabled": False, "connected": False,
                                         "tools": [], "server": {}}


def test_health_error_path(patched):
    patched["client"].error = RuntimeError("down")
    mgr = mcp_client.MCPManager()
    mgr.enabled = True
    mgr.transport = "stdio"
    health = asyncio.run(mgr.health())
    assert health["connected"] is False
    assert "RuntimeError" in health["error"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))