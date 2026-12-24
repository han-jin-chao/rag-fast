"""测试版本机制在「索引切块」与「检索过滤」中的行为。

覆盖：
  · split_nodes_with_parents 给子块写入 version（含 version=None 不写版本）；
  · 检索后过滤：混合版本节点按 version 过滤只保留目标版本；
  · version=None（无活跃版本）时不过滤。

index.py / retriever.py 在导入期依赖 llama_index / pymilvus，本环境未安装，
故在导入前注入最小替身（不触碰真实依赖，也不启动 Milvus）。
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest


# --------------------------------------------------------------------------
# 依赖替身：让 meter_kb.index / meter_kb.retriever 可在无 llama_index 环境下导入
# --------------------------------------------------------------------------
class _FakeNode:
    """兼容 llama_index TextNode 的最小节点（含字符偏移）。"""

    def __init__(self, text="", metadata=None, node_id=None, start=None, end=None):
        self.text = text
        self.id_ = node_id
        self.node_id = node_id
        self.metadata = dict(metadata or {})
        if start is not None:
            self.start_char_offset = start
        if end is not None:
            self.end_char_offset = end


# 由测试注入的母块 / 子块（_FakeSentenceSplitter 按 chunk_size 区分返回）
_FAKE_PARENT_NODES: list = []
_FAKE_CHILD_NODES: list = []


class _FakeSentenceSplitter:
    """按 chunk_size 区分母块 / 子块切分器，返回测试注入的节点。"""

    def __init__(self, *args, chunk_size=None, chunk_overlap=0, **kwargs):
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    def get_nodes_from_documents(self, documents, **kwargs):
        import meter_kb.config as config

        if self._chunk_size == config.PARENT_CHILD["chunk_size"]:
            return list(_FAKE_PARENT_NODES)
        return list(_FAKE_CHILD_NODES)


class _FakeRetriever:
    """假检索器：retrieve 直接返回固定节点。"""

    def __init__(self, nodes):
        self._nodes = list(nodes)

    def retrieve(self, *args, **kwargs):
        return list(self._nodes)


class _FakeIndex:
    """假索引：as_retriever 返回固定节点列表。"""

    def __init__(self, nodes):
        self._nodes = list(nodes)

    def as_retriever(self, *args, **kwargs):
        return _FakeRetriever(self._nodes)


def _module(name, **attrs):
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        sys.modules[name] = module
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


def _install_llama_stubs():
    """注入 llama_index / pymilvus 最小替身（幂等）。"""
    llama_index = _module("llama_index")
    llama_index.__path__ = getattr(llama_index, "__path__", [])
    core = _module("llama_index.core")
    core.__path__ = getattr(core, "__path__", [])
    llama_index.core = core
    # index.py 顶层 from llama_index.core import ...
    core.Settings = SimpleNamespace(embed_model=None)
    core.SimpleDirectoryReader = object
    core.StorageContext = object
    core.VectorStoreIndex = object
    # node_parser.SentenceSplitter
    node_parser = _module(
        "llama_index.core.node_parser", SentenceSplitter=_FakeSentenceSplitter
    )
    core.node_parser = node_parser
    # vector_stores.milvus
    vector_stores = _module("llama_index.vector_stores")
    vector_stores.__path__ = []
    llama_index.vector_stores = vector_stores
    milvus = _module("llama_index.vector_stores.milvus", MilvusVectorStore=object)
    milvus.__path__ = []
    vector_stores.milvus = milvus
    milvus_utils = _module(
        "llama_index.vector_stores.milvus.utils", BM25BuiltInFunction=object
    )
    milvus.utils = milvus_utils
    # pymilvus
    _module("pymilvus", MilvusClient=object, DataType=SimpleNamespace(VARCHAR="VARCHAR"))


_install_llama_stubs()

from meter_kb import index as index_module  # noqa: E402
from meter_kb import retriever as retriever_module  # noqa: E402
from meter_kb.config import RETRIEVE_MODES  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_fake_nodes():
    _FAKE_PARENT_NODES.clear()
    _FAKE_CHILD_NODES.clear()
    yield
    _FAKE_PARENT_NODES.clear()
    _FAKE_CHILD_NODES.clear()


def _doc(file_name="a.md", text="正文内容"):
    return SimpleNamespace(
        metadata={"file_name": file_name, "file_path": f"/docs/{file_name}"},
        text=text,
    )


def _parent_node(file_name="a.md", node_id="p1", start=0, end=100):
    return _FakeNode(
        "母块上下文", {"file_name": file_name}, node_id=node_id, start=start, end=end
    )


def _child_node(text="子块内容", start=10, end=20, file_name="a.md"):
    return _FakeNode(text, {"file_name": file_name}, start=start, end=end)


def _scored_node(version, score=0.5, text="t"):
    """构造兼容 NodeWithScore 的节点（.node.metadata 携带 version）。"""
    node = SimpleNamespace(metadata={"version": version}, text=text)
    return SimpleNamespace(node=node, score=score)


# ============================ split_nodes_with_parents 写 version ============================
def test_split_writes_version_to_children():
    _FAKE_PARENT_NODES.append(_parent_node())
    _FAKE_CHILD_NODES.append(_child_node())

    nodes = index_module.split_nodes_with_parents(
        [_doc()], version="v20260201-101010"
    )

    assert len(nodes) == 1
    child = nodes[0]
    assert child.metadata["version"] == "v20260201-101010"
    # 子母关联仍然生效
    assert child.metadata["parent_id"] == "p1"
    assert child.metadata["parent_text"] == "母块上下文"
    assert child.metadata["parent_index"] == 0


def test_split_writes_version_to_all_children():
    _FAKE_PARENT_NODES.append(_parent_node())
    _FAKE_CHILD_NODES.extend(
        [_child_node(start=1, end=2), _child_node(start=3, end=4)]
    )

    nodes = index_module.split_nodes_with_parents([_doc()], version="vX")
    assert len(nodes) == 2
    assert all(n.metadata["version"] == "vX" for n in nodes)


def test_split_version_none_writes_empty_tag():
    _FAKE_PARENT_NODES.append(_parent_node())
    _FAKE_CHILD_NODES.append(_child_node())

    nodes = index_module.split_nodes_with_parents([_doc()])  # version 缺省

    assert len(nodes) == 1
    # version=None 时不写版本号（空串），而非丢弃该块
    assert nodes[0].metadata["version"] == ""


def test_split_empty_version_writes_empty_tag():
    _FAKE_PARENT_NODES.append(_parent_node())
    _FAKE_CHILD_NODES.append(_child_node())

    nodes = index_module.split_nodes_with_parents([_doc()], version="")
    assert nodes[0].metadata["version"] == ""


# ============================ 后过滤逻辑 ============================
def test_post_filter_keeps_only_target_version():
    nodes = [
        _scored_node("v1"),
        _scored_node("v2"),
        _scored_node("v3"),
        _scored_node("v2"),
    ]
    vr = retriever_module._VersionFilterRetriever(
        _FakeIndex(nodes), RETRIEVE_MODES["fast"], "v2"
    )
    result = vr.retrieve("query")
    assert [n.node.metadata["version"] for n in result] == ["v2", "v2"]


def test_post_filter_respects_top_k():
    nodes = [_scored_node("vx") for _ in range(10)]
    cfg = SimpleNamespace(retrieve_top_k=3)
    vr = retriever_module._VersionFilterRetriever(_FakeIndex(nodes), cfg, "vx")
    assert len(vr.retrieve("q")) == 3


def test_post_filter_no_match_returns_empty():
    nodes = [_scored_node("v1"), _scored_node("v3")]
    vr = retriever_module._VersionFilterRetriever(
        _FakeIndex(nodes), RETRIEVE_MODES["fast"], "v9"
    )
    assert vr.retrieve("q") == []


def test_build_retriever_filters_by_version():
    nodes = [_scored_node(v) for v in ("v1", "v2", "v2", "v3")]
    retriever = retriever_module.build_retriever(_FakeIndex(nodes), "fast", "v2")
    result = retriever.retrieve("query")
    assert [n.node.metadata["version"] for n in result] == ["v2", "v2"]


# ============================ version=None 时不过滤 ============================
def test_build_retriever_without_version_does_not_filter(monkeypatch):
    # 无活跃版本时，version=None 走不过滤路径，返回全部节点
    monkeypatch.setattr(retriever_module, "_active_version", lambda: None)
    nodes = [_scored_node(v) for v in ("v1", "", "v3")]
    retriever = retriever_module.build_retriever(_FakeIndex(nodes), "fast", None)
    assert len(retriever.retrieve("q")) == 3


def test_build_retriever_uses_active_version_when_version_none(monkeypatch):
    # version=None 但有活跃版本时，按活跃版本过滤
    monkeypatch.setattr(retriever_module, "_active_version", lambda: "v2")
    nodes = [_scored_node(v) for v in ("v1", "v2", "v3")]
    retriever = retriever_module.build_retriever(_FakeIndex(nodes), "fast", None)
    result = retriever.retrieve("q")
    assert [n.node.metadata["version"] for n in result] == ["v2"]