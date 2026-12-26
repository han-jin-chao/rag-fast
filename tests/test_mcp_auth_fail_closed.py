"""测试 MCP 鉴权 fail-closed：HTTP 传输但 MCP_AUTH_ENABLED=false 时必须拒绝启动。

背景：`_REQUIRE_AUTH` 是进程级默认 False，若以 http 启动却没开鉴权，
HTTP 端口会无鉴权全开放（鉴权被静默关闭）。这里锁定两件事：
1) 纯函数 `_resolve_require_auth` 的判定表；
2) `main()` 在 http/streamable-http 且鉴权未开时 fail-closed（stderr + SystemExit(2)，
   绝不继续 `mcp.run(...)`）。

本地测试环境未安装 mcp 包（它只在 ai-service 镜像里），按
tests/test_mcp_client_lifecycle.py 的既有套路注入最小替身模块。
"""

from __future__ import annotations

import importlib.util
import sys
import types

import pytest


def _install_mcp_stubs() -> None:
    """mcp 缺失时注入最小替身，保证可导入被测模块；已安装则什么都不做。"""
    if importlib.util.find_spec("mcp") is not None:
        return

    class _Settings:
        def __init__(self) -> None:
            self.host = "127.0.0.1"
            self.port = 0
            self.streamable_http_path = "/mcp"
            self.transport_security = None

    class _FastMCP:
        def __init__(self, name, instructions=None, token_verifier=None, auth=None):
            self.name = name
            self.instructions = instructions
            self.token_verifier = token_verifier
            self.auth = auth
            self.settings = _Settings()

        def tool(self, *args, **kwargs):
            def decorator(fn):
                return fn

            return decorator

        def run(self, *args, **kwargs):  # pragma: no cover - 测试里总是被 monkeypatch
            raise AssertionError("stub FastMCP.run 不应被真实调用")

    class _AccessToken:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class _AuthSettings:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class _TransportSecuritySettings:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    def _mod(name: str, **attrs) -> types.ModuleType:
        module = types.ModuleType(name)
        module.__path__ = []  # 允许作为包被继续 import
        for key, value in attrs.items():
            setattr(module, key, value)
        sys.modules[name] = module
        return module

    _mod("mcp")
    _mod("mcp.server")
    _mod("mcp.server.fastmcp", FastMCP=_FastMCP)
    _mod("mcp.server.transport_security", TransportSecuritySettings=_TransportSecuritySettings)
    _mod("mcp.server.auth")
    _mod("mcp.server.auth.provider", AccessToken=_AccessToken)
    _mod("mcp.server.auth.settings", AuthSettings=_AuthSettings)
    _mod("mcp.server.auth.middleware")
    _mod("mcp.server.auth.middleware.auth_context", get_access_token=lambda: None)


_install_mcp_stubs()

mcp_server = pytest.importorskip("meter_kb.mcp_server")


@pytest.mark.parametrize(
    ("transport", "auth_enabled", "expected"),
    [
        ("stdio", False, False),
        ("stdio", True, False),
        ("http", True, True),
        ("http", False, False),
        ("streamable-http", False, False),
    ],
)
def test_resolve_require_auth(transport, auth_enabled, expected):
    assert mcp_server._resolve_require_auth(transport, auth_enabled) is expected


def test_main_http_without_auth_fails_closed(monkeypatch, capsys):
    calls = []

    monkeypatch.setattr(mcp_server, "_REQUIRE_AUTH", False)
    monkeypatch.setattr(mcp_server, "MCP_AUTH_ENABLED", False)
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(sys, "argv", ["mcp_server", "--transport", "http"])

    with pytest.raises(SystemExit) as exc:
        mcp_server.main()

    assert exc.value.code == 2
    assert calls == []
    assert "MCP_AUTH_ENABLED" in capsys.readouterr().err


def test_main_streamable_http_without_auth_fails_closed(monkeypatch):
    calls = []

    monkeypatch.setattr(mcp_server, "_REQUIRE_AUTH", False)
    monkeypatch.setattr(mcp_server, "MCP_AUTH_ENABLED", False)
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(sys, "argv", ["mcp_server", "--transport", "streamable-http"])

    with pytest.raises(SystemExit) as exc:
        mcp_server.main()

    assert exc.value.code == 2
    assert calls == []


def test_main_http_with_auth_starts(monkeypatch):
    calls = []

    monkeypatch.setattr(mcp_server, "_REQUIRE_AUTH", False)
    monkeypatch.setattr(mcp_server, "MCP_AUTH_ENABLED", True)
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(sys, "argv", ["mcp_server", "--transport", "http"])

    mcp_server.main()

    assert len(calls) == 1
    assert calls[0][1] == {"transport": "streamable-http"}


def test_main_stdio_starts_without_auth(monkeypatch):
    calls = []

    monkeypatch.setattr(mcp_server, "_REQUIRE_AUTH", False)
    monkeypatch.setattr(mcp_server, "MCP_AUTH_ENABLED", False)
    monkeypatch.setattr(mcp_server.mcp, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(sys, "argv", ["mcp_server"])

    mcp_server.main()

    assert calls == [((), {"transport": "stdio"})]
