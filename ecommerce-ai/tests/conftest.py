"""测试夹具与依赖替身（项目B ecommerce-ai）。

本文件职责：
  1. 在测试收集阶段，为“缺失的重型依赖”（llama-index / langgraph / langchain /
     milvus 等）安装轻量替身（stub），使 ecom_kb / service 能在“只装 pytest + fastapi”
     的环境下被 import；真实外部服务（Milvus / LLM / 网络 / DB）一律不参与测试。
  2. 提供可复用的 fixture：临时 registry 落盘路径、样例 Registry、临时运行时配置路径、
     配置快照还原、mock 运行时状态、商品/素材接口的 TestClient。

说明：替身只补齐“导入期需要的符号”，不做任何真实推理；各测试通过 monkeypatch
进一步替换 make_chat_llm / retrieve 等函数，做到完全离线、确定性可复现。
"""

from __future__ import annotations

import copy
import importlib
import sys
import types
from pathlib import Path

import pytest

# 保证从任意目录运行都能 import ecom_kb / service
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


# --------------------------------------------------------------------------- #
# 1. 依赖替身（仅在真实包缺失时安装）
# --------------------------------------------------------------------------- #
def _ensure(name: str, **attrs):
    """确保 sys.modules[name] 可用；缺失则用给定属性构造替身模块。"""
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001
        pass
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        sys.modules[name] = module
    for key, value in attrs.items():
        setattr(module, key, value)
    if "." in name:
        parent_name, _, child = name.rpartition(".")
        parent = sys.modules.get(parent_name) or _ensure(parent_name)
        setattr(parent, child, module)
    return module


class _Dummy:
    """通用占位对象：接受任意构造参数。"""

    def __init__(self, *args, **kwargs):
        pass


class _FakeSettings:
    llm = None
    embed_model = None


class _FakeStateGraph(_Dummy):
    """最小 StateGraph：链式注册后 compile 返回自身，供 build_graph 冒烟。"""

    def add_node(self, *args, **kwargs):
        return self

    def add_edge(self, *args, **kwargs):
        return self

    def add_conditional_edges(self, *args, **kwargs):
        return self

    def compile(self, *args, **kwargs):
        return self


class _FakeStructuredTool(_Dummy):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, value in kwargs.items():
            setattr(self, key, value)

    @classmethod
    def from_function(cls, func=None, name=None, description=None, **kwargs):
        inst = cls()
        inst.func = func
        inst.name = name
        inst.description = description
        return inst


def _install_stubs() -> None:
    # llama-index 系列
    _ensure("llama_index")
    _ensure(
        "llama_index.core",
        Settings=_FakeSettings,
        SimpleDirectoryReader=_Dummy,
        StorageContext=_Dummy,
        VectorStoreIndex=_Dummy,
    )
    _ensure("llama_index.core.node_parser", SentenceSplitter=_Dummy)
    _ensure("llama_index.embeddings")
    _ensure("llama_index.embeddings.openai", OpenAIEmbedding=_Dummy)
    _ensure("llama_index.llms")
    _ensure("llama_index.llms.openai", OpenAI=_Dummy)
    _ensure("llama_index.vector_stores")
    _ensure("llama_index.vector_stores.milvus", MilvusVectorStore=_Dummy)
    # langgraph 系列
    _ensure("langgraph")
    _ensure("langgraph.graph", END="__end__", START="__start__", StateGraph=_FakeStateGraph)
    _ensure(
        "langgraph.graph.message",
        add_messages=lambda left, right: list(left or []) + list(right or []),
    )
    _ensure("langgraph.prebuilt", create_react_agent=lambda *a, **k: None)
    # langchain 系列
    _ensure("langchain_core")
    _ensure("langchain_core.tools", StructuredTool=_FakeStructuredTool)
    # mcp adapters（mcp_client 导入期需要；测试用 monkeypatch 替换为假实现）
    _ensure("langchain_mcp_adapters")
    _ensure("langchain_mcp_adapters.client", MultiServerMCPClient=_Dummy)


_install_stubs()


# --------------------------------------------------------------------------- #
# 2. fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture
def tmp_registry_file(tmp_path, monkeypatch):
    """把注册表落盘路径指向临时文件，避免污染仓库 data/registry.json。"""
    import ecom_kb.registry as registry_module

    path = tmp_path / "registry.json"
    monkeypatch.setattr(registry_module, "REGISTRY_FILE", str(path))
    return path


@pytest.fixture
def sample_registry(tmp_registry_file):
    """预置 3 个节点（n1/n2 服务、n3 素材）与一条 round_robin 路由的注册表。"""
    from ecom_kb.registry import Registry

    reg = Registry()
    reg.register_node(
        {"nodeCode": "n1", "nodeName": "服务节点1", "agentRole": "service",
         "weight": 100, "endpoint": "http://n1"}
    )
    reg.register_node(
        {"nodeCode": "n2", "nodeName": "服务节点2", "agentRole": "service",
         "weight": 200, "endpoint": "http://n2"}
    )
    reg.register_node(
        {"nodeCode": "n3", "nodeName": "素材节点", "agentRole": "material", "weight": 100}
    )
    reg.save_route({"routeKey": "ask", "strategy": "round_robin", "agentRole": "service"})
    return reg


@pytest.fixture
def tmp_config_path(tmp_path, monkeypatch):
    """把运行时配置落盘路径指向临时文件。"""
    import ecom_kb.config as config_module

    path = tmp_path / "runtime_config.json"
    monkeypatch.setattr(config_module, "RUNTIME_CONFIG_PATH", str(path))
    return path


@pytest.fixture
def restore_config():
    """快照并还原被测试改写的配置字典与标量，避免用例间串味。"""
    import ecom_kb.config as config_module

    dicts = ("CHAT", "EMBEDDING", "RERANK")
    scalars = (
        "MAX_TOOL_CALLS", "AGENT_RECURSION_LIMIT", "TOOL_RESULT_PREVIEW_LEN",
        "DEFAULT_THREAD_ID", "MCP_HEARTBEAT_TTL", "CLUSTER_HEARTBEAT_TTL",
        "CLUSTER_DEFAULT_STRATEGY", "CLUSTER_LOG_MAX", "MCP_PROTOCOL_VERSION",
    )
    saved_dicts = {name: copy.deepcopy(getattr(config_module, name)) for name in dicts}
    saved_scalars = {name: getattr(config_module, name) for name in scalars}
    yield
    for name, value in saved_dicts.items():
        target = getattr(config_module, name)
        target.clear()
        target.update(value)
    for name, value in saved_scalars.items():
        setattr(config_module, name, value)


@pytest.fixture
def mock_state():
    """模拟 service.app_state.state 的最小运行时状态（不含任何外部资源）。"""
    state = types.SimpleNamespace()
    state.mcp = None
    state.mcp_tools = []
    state.index = None
    state.ingest_status = {"running": False, "last_result": None, "last_time": None}
    return state


@pytest.fixture
def catalog_client():
    """挂载商品/素材路由的 FastAPI TestClient（不触发 lifespan / 外部服务）。"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from service.routers import catalog

    app = FastAPI()
    app.include_router(catalog.router)
    return TestClient(app)