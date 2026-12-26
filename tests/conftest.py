"""pytest 公共夹具：隔离重依赖，提供临时配置路径与样例节点。

项目源码的 meter_kb/__init__.py 会导入 langchain / llama_index 等运行期重依赖，
而测试环境只保证安装 pytest。本文件在收集测试前完成两件事：

1. 用带 __path__ 的轻量包替身接管 meter_kb，跳过 __init__ 的重依赖导入；
2. 当 requests / llama_index / langchain_openai 缺失时注入最小替身，
   使 domain / config / evaluation / retriever / ragas_eval 等纯逻辑模块
   可以脱离 Milvus、LLM 与网络独立导入。

夹具还负责在每个测试后还原 config 模块被运行时覆盖修改的全局状态，
避免用例之间互相污染。
"""

from __future__ import annotations

import copy
import importlib
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.resolve()
PKG_DIR = PROJECT_ROOT / "meter_kb"

_CONFIG_DICTS = (
    "CHAT", "EMBEDDING", "RERANK", "PARENT_CHILD", "TOKEN_METER", "RAGAS",
    "AGENT_FAILURE", "AGENT_TIERING", "AGENT_CONCURRENCY",
)
_CONFIG_SCALARS = (
    "MAX_TOOL_CALLS",
    "AGENT_RECURSION_LIMIT",
    "TOOL_RESULT_PREVIEW_LEN",
    "SYSTEM_PROMPT",
    "RAG_SYSTEM_PROMPT",
    "AGENT_BACKEND",
    "SEARXNG_BASE_URL",
    "OUT_OF_DOMAIN_MIN_SCORE",
    "RUNTIME_CONFIG_PATH",
)


def _top_level_available(module_name: str) -> bool:
    """判断顶层第三方包是否可导入（不触发其 __init__ 副作用）。"""
    top = module_name.split(".")[0]
    try:
        return importlib.util.find_spec(top) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def _install_module(name: str, **attributes: Any) -> types.ModuleType:
    """把轻量替身模块注册进 sys.modules 并挂载属性。"""
    module = types.ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _bootstrap_meter_kb() -> None:
    """在导入任何 meter_kb 子模块前完成依赖替身注入。"""
    # 1) 空壳 meter_kb 包：保留 __path__ 让子模块正常定位，但不执行 __init__。
    if "meter_kb" not in sys.modules:
        package = _install_module("meter_kb")
        package.__path__ = [str(PKG_DIR)]

    # 2) requests：retriever 仅在函数体内调用，空模块即可满足导入。
    if "requests" not in sys.modules and not _top_level_available("requests"):
        _install_module("requests")

    # 3) llama_index.core.schema.NodeWithScore：retriever 的函数注解在定义时求值。
    if not _top_level_available("llama_index"):
        llama_index = sys.modules.get("llama_index")
        if llama_index is None:
            llama_index = _install_module("llama_index")
        llama_index.__path__ = []

        core = sys.modules.get("llama_index.core")
        if core is None:
            core = _install_module("llama_index.core")
        core.__path__ = []
        llama_index.core = core

        schema = sys.modules.get("llama_index.core.schema")
        if schema is None:

            class NodeWithScore:  # 仅占位，测试用 SimpleNamespace 构造节点
                pass

            schema = _install_module(
                "llama_index.core.schema", NodeWithScore=NodeWithScore
            )
        core.schema = schema

    # 4) meter_kb.llm：真实实现依赖 llama_index / langchain_openai，缺失时用替身。
    if "meter_kb.llm" not in sys.modules:
        try:
            importlib.import_module("meter_kb.llm")
        except ImportError:

            def _make_chat_llm(*args, **kwargs):
                return None

            def _get_siliconflow_key():
                return None

            llm_stub = _install_module(
                "meter_kb.llm",
                make_chat_llm=_make_chat_llm,
                make_lite_llm=_make_chat_llm,
                get_siliconflow_key=_get_siliconflow_key,
                setup_embed=lambda *args, **kwargs: None,
                setup_llm=_make_chat_llm,
            )
            setattr(sys.modules["meter_kb"], "llm", llm_stub)


_bootstrap_meter_kb()


@pytest.fixture(autouse=True)
def restore_config_state():
    """每个测试后还原 config 全局状态，防止运行时覆盖污染其他用例。"""
    import meter_kb.config as config_module

    dict_snapshot = {
        name: copy.deepcopy(getattr(config_module, name)) for name in _CONFIG_DICTS
    }
    scalar_snapshot = {
        name: getattr(config_module, name) for name in _CONFIG_SCALARS
    }
    retrieve_snapshot = dict(config_module.RETRIEVE_MODES)

    yield

    for name, snapshot in dict_snapshot.items():
        target = getattr(config_module, name)
        target.clear()
        target.update(snapshot)
    for name, value in scalar_snapshot.items():
        setattr(config_module, name, value)
    config_module.RETRIEVE_MODES.clear()
    config_module.RETRIEVE_MODES.update(retrieve_snapshot)


@pytest.fixture
def runtime_config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把运行时配置覆盖文件指向 tmp_path，避免读写真实 data/ 目录。"""
    import meter_kb.config as config_module

    path = tmp_path / "runtime_config.json"
    monkeypatch.setattr(config_module, "RUNTIME_CONFIG_PATH", str(path))
    return path


@pytest.fixture
def eval_dataset_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把评测数据集目录指向 tmp_path。"""
    from meter_kb.ragas_eval import dataset

    directory = tmp_path / "datasets"
    monkeypatch.setattr(dataset, "EVAL_DATASET_DIR", directory)
    return directory


@pytest.fixture
def history_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把评测历史 sqlite 指向 tmp_path。"""
    import meter_kb.config as config_module

    database = tmp_path / "eval" / "history.db"
    monkeypatch.setattr(config_module, "EVAL_HISTORY_DB", str(database))
    monkeypatch.setattr(config_module, "EVAL_DIR", str(tmp_path / "eval"))
    return database


@pytest.fixture
def make_node():
    """构造兼容 llama_index NodeWithScore 的轻量节点。

    file_name=None 时不写入 file_name 键，用于覆盖“未知”兜底分支。
    """

    def _make(
        file_name: str | None = None,
        score: float | None = 0.0,
        text: str = "",
        **metadata: Any,
    ):
        meta = dict(metadata)
        if file_name is not None:
            meta["file_name"] = file_name
        node = SimpleNamespace(metadata=meta, text=text)
        return SimpleNamespace(node=node, score=score)

    return _make


@pytest.fixture
def sample_nodes(make_node):
    """一组跨文件的样例召回节点（已按相关性降序）。"""
    return [
        make_node("规程.pdf", 0.95, "规程正文一"),
        make_node("规程.pdf", 0.80, "规程正文二"),
        make_node("规约.pdf", 0.90, "规约正文"),
        make_node("说明书.pdf", 0.70, "说明书正文"),
    ]


@pytest.fixture
def sample_dataset():
    """两条用例的样例评测数据集。"""
    from meter_kb.ragas_eval.dataset import EvalCase, EvalDataset

    return EvalDataset(
        id="ds-sample",
        name="样例数据集",
        version="1.0",
        description="测试用",
        cases=[
            EvalCase(
                id="case-1",
                group="规程",
                question="电表如何校准？",
                expected_answer="按规程要求定期校准。",
                expected_docs=["规程.pdf"],
                tags=["校准"],
            ),
            EvalCase(
                id="case-2",
                group="报文",
                question="DL/T 645 报文帧结构是什么？",
                expected_answer="见规约中的帧格式说明。",
                expected_docs=["规约.pdf"],
                difficulty="hard",
            ),
        ],
    )