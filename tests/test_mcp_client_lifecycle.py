"""测试 meter_kb.mcp_client 的连接生命周期：探测/重连/关闭都必须释放 MCP client。

真实 langchain-mcp-adapters 在测试环境不可用，且其导入会拉起 langchain 重依赖，
因此这里在 sys.modules 注入最小替身模块，再导入 meter_kb.mcp_client；
MultiServerMCPClient 用带 close 计数的假类 monkeypatch。

只依赖 pytest + 标准库 asyncio.run，不依赖 pytest-asyncio 插件。
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _install_langchain_stubs() -> None:
    """langchain_core / langchain_mcp_adapters 缺失时注入最小替身，保证可导入被测模块。"""
    if "langchain_core" not in sys.modules:
        core = types.ModuleType("langchain_core")
        core.__path__ = []
        tools = types.ModuleType("langchain_core.tools")

        class _StructuredTool:
            def __init__(self, name="", description="", args_schema=None, **kwargs):
                self.name = name
                self.description = description
                self.args_schema = args_schema
                self.kwargs = kwargs

        tools.StructuredTool = _StructuredTool
        core.tools = tools
        sys.modules["langchain_core"] = core
        sys.modules["langchain_core.tools"] = tools

    if "langchain_mcp_adapters" not in sys.modules:
        adapters = types.ModuleType("langchain_mcp_adapters")
        adapters.__path__ = []
        client_mod = types.ModuleType("langchain_mcp_adapters.client")

        class _MultiServerMCPClient:
            def __init__(self, *args, **kwargs):
                raise RuntimeError("测试中必须 monkeypatch MultiServerMCPClient")

        client_mod.MultiServerMCPClient = _MultiServerMCPClient
        adapters.client = client_mod
        sys.modules["langchain_mcp_adapters"] = adapters
        sys.modules["langchain_mcp_adapters.client"] = client_mod


_install_langchain_stubs()

from meter_kb import mcp_client as mc  # noqa: E402 需在替身注入后导入


class _Tool:
    """假工具：mcp_client._wrap 只读取 name / description / args_schema / coroutine。"""

    name = "check_protocol_frame"
    description = "校验规约帧"
    args_schema = None

    async def coroutine(self, *args, **kwargs):
        return "ok"


class _PlainTool:
    """不在本地降级表中的工具，mcp_client._wrap 原样返回。"""

    name = "remote_only_tool"
    description = "仅远端工具"
    args_schema = None


def _server_info() -> dict:
    return {
        "check_protocol_frame": types.SimpleNamespace(
            instructions="帧校验", model_dump=lambda mode=None: {"instructions": "帧校验"}
        )
    }


class FakeClient:
    """带 close 计数的假 MultiServerMCPClient（aclose 优先分支）。"""

    instances: list["FakeClient"] = []
    close_error: Exception | None = None

    def __init__(self, servers, **kwargs):
        self.servers = servers
        self.aclose_calls = 0
        self.aexit_calls = 0
        type(self).instances.append(self)

    async def get_tools(self):
        return [_Tool(), _PlainTool()]

    async def get_server_info(self):
        return _server_info()

    async def aclose(self):
        self.aclose_calls += 1
        if type(self).close_error is not None:
            raise type(self).close_error


class AexitOnlyClient:
    """只有 __aexit__ 的假 client（旧版本兼容分支）。"""

    instances: list["AexitOnlyClient"] = []

    def __init__(self, servers, **kwargs):
        self.servers = servers
        self.aclose_calls = 0
        self.aexit_calls = 0
        type(self).instances.append(self)

    async def get_tools(self):
        return [_Tool(), _PlainTool()]

    async def get_server_info(self):
        return _server_info()

    async def __aexit__(self, exc_type, exc, tb):
        self.aexit_calls += 1
        return False


@pytest.fixture(autouse=True)
def audit_to_tmp(tmp_path, monkeypatch):
    """审计日志指向 tmp_path，避免污染真实 data/ 目录。"""
    monkeypatch.setattr(mc, "MCP_AUDIT_LOG", str(tmp_path / "mcp_client_audit.jsonl"))


@pytest.fixture
def fake_client_cls(monkeypatch):
    FakeClient.instances = []
    FakeClient.close_error = None
    monkeypatch.setattr(mc, "MultiServerMCPClient", FakeClient)
    return FakeClient


@pytest.fixture
def aexit_client_cls(monkeypatch):
    AexitOnlyClient.instances = []
    monkeypatch.setattr(mc, "MultiServerMCPClient", AexitOnlyClient)
    return AexitOnlyClient


def test_health_closes_client_after_probe(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        result = await manager.health()
        assert result["connected"] is True
        assert result["tools"] == ["check_protocol_frame", "remote_only_tool"]
        assert len(fake_client_cls.instances) == 1
        assert fake_client_cls.instances[0].aclose_calls == 1

    asyncio.run(main())


def test_health_still_returns_error_when_close_fails(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        fake_client_cls.close_error = RuntimeError("close boom")
        result = await manager.health()
        assert result["connected"] is True
        assert result["tools"] == ["check_protocol_frame", "remote_only_tool"]
        assert fake_client_cls.instances[0].aclose_calls == 1

    asyncio.run(main())


def test_connect_failure_does_not_leave_client_behind(fake_client_cls, monkeypatch):
    async def boom(self):
        raise RuntimeError("handshake failed")

    monkeypatch.setattr(fake_client_cls, "get_tools", boom)

    async def main():
        manager = mc.MCPManager()
        tools = await manager.connect()
        assert tools == []
        assert manager.connected is False
        assert len(fake_client_cls.instances) == 1
        assert fake_client_cls.instances[0].aclose_calls == 1

    asyncio.run(main())


def test_reconnect_closes_previous_client(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        first = await manager.connect()
        second = await manager.connect()
        assert len(first) == len(second) == 2
        assert len(fake_client_cls.instances) == 2
        assert fake_client_cls.instances[0].aclose_calls >= 1
        assert manager.connected is True
        await manager.close()
        assert fake_client_cls.instances[1].aclose_calls >= 1

    asyncio.run(main())


def test_close_releases_client_and_marks_disconnected(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        await manager.connect()
        assert manager.connected is True
        await manager.close()
        assert fake_client_cls.instances[0].aclose_calls == 1
        assert manager.connected is False
        assert manager.tools == []
        await manager.close()  # 幂等：重复关闭不重复计数
        assert fake_client_cls.instances[0].aclose_calls == 1

    asyncio.run(main())


def test_health_close_error_does_not_fail_probe(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        fake_client_cls.close_error = RuntimeError("close boom")
        result = await manager.health()
        assert result["connected"] is True
        assert result["tools"] == ["check_protocol_frame", "remote_only_tool"]
        assert fake_client_cls.instances[0].aclose_calls == 1

    asyncio.run(main())


def test_connect_close_error_still_succeeds(fake_client_cls):
    async def main():
        manager = mc.MCPManager()
        fake_client_cls.close_error = RuntimeError("close boom")
        await manager.connect()
        fake_client_cls.close_error = None
        tools = await manager.connect()  # 旧 client 关闭失败也不影响本次连接
        assert len(tools) == 2
        assert manager.connected is True

    asyncio.run(main())


def test_client_without_aclose_uses_aexit(aexit_client_cls):
    async def main():
        manager = mc.MCPManager()
        await manager.connect()
        await manager.close()
        assert aexit_client_cls.instances[0].aexit_calls == 1
        assert aexit_client_cls.instances[0].aclose_calls == 0
        assert manager.connected is False

    asyncio.run(main())


def test_client_without_any_close_api_is_skipped(monkeypatch):
    created: list[object] = []

    class NoCloseClient:
        def __init__(self, servers, **kwargs):
            created.append(self)

        async def get_tools(self):
            return [_Tool()]

        async def get_server_info(self):
            return _server_info()

    monkeypatch.setattr(mc, "MultiServerMCPClient", NoCloseClient)

    async def main():
        manager = mc.MCPManager()
        tools = await manager.connect()
        assert len(tools) == 1
        await manager.close()
        assert manager.connected is False
        assert len(created) == 1

    asyncio.run(main())
