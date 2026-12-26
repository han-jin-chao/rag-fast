"""测试 ensure_version_field 失败路径：禁止 overwrite=True 重建清空线上索引。

P0 背景：新增 version 字段失败时若直接 make_vector_store(overwrite=True) 重建
collection，已有索引数据全部丢失且无备份。期望行为是保留原集合、置
rebuilt=False / field_present=False、给出人工处理提示，并抛 RuntimeError。

index.py 在导入期依赖 llama_index / pymilvus，本机未安装。为不污染同进程内
同样注入替身的 test_version_filter，本测试用独立子进程完成运行时验证。
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_SCRIPT = textwrap.dedent(
    """
    import sys, types
    from types import SimpleNamespace

    class _Placeholder:
        pass

    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__path__ = []
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    li = mod("llama_index")
    core = mod(
        "llama_index.core",
        Settings=SimpleNamespace(embed_model=None),
        SimpleDirectoryReader=_Placeholder,
        StorageContext=_Placeholder,
        VectorStoreIndex=_Placeholder,
    )
    li.core = core
    mod("llama_index.core.node_parser", SentenceSplitter=_Placeholder)
    vs = mod("llama_index.vector_stores")
    li.vector_stores = vs
    mil = mod("llama_index.vector_stores.milvus", MilvusVectorStore=_Placeholder)
    vs.milvus = mil
    mil.utils = mod(
        "llama_index.vector_stores.milvus.utils", BM25BuiltInFunction=_Placeholder
    )
    mod(
        "pymilvus",
        DataType=SimpleNamespace(VARCHAR="VARCHAR"),
        MilvusClient=_Placeholder,
    )

    from meter_kb import index as idx

    class FakeClient:
        def __init__(self, fields, err=None):
            self.fields = list(fields)
            self.err = err
            self.closed = False
            self.add_called = 0

        def has_collection(self, **kwargs):
            return True

        def describe_collection(self, **kwargs):
            return {"fields": list(self.fields)}

        def add_collection_field(self, **kwargs):
            self.add_called += 1
            if self.err is not None:
                raise self.err
            self.fields.append({"name": "version"})

        def close(self):
            self.closed = True

    rebuilt = []

    def fake_make_vector_store(*args, **kwargs):
        rebuilt.append(kwargs)
        raise AssertionError("不应重建 collection（overwrite=True）")

    idx.make_vector_store = fake_make_vector_store

    # 1) 加字段失败：保留集合、抛 RuntimeError、关闭 client、不重建
    client = FakeClient([{"name": "id"}], RuntimeError("milvus 不支持新增字段"))
    idx.make_milvus_client = lambda: client
    try:
        idx.ensure_version_field()
    except RuntimeError as exc:
        assert "milvus 不支持新增字段" in str(exc), str(exc)
        assert client.closed is True
        assert client.add_called == 1
        assert rebuilt == [], rebuilt
    else:
        raise AssertionError("加字段失败时必须抛 RuntimeError")

    # 2) version 字段已存在：正常返回，不抛异常
    client2 = FakeClient([{"name": "id"}, {"name": "version"}])
    idx.make_milvus_client = lambda: client2
    report = idx.ensure_version_field()
    assert report["field_present"] is True, report
    assert client2.closed is True

    print("OK")
    """
)


def test_add_version_field_failure_keeps_collection():
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_source_has_no_overwrite_rebuild():
    """静态兜底：ensure_version_field 函数体内不得再出现 overwrite=True。"""
    source = (ROOT / "meter_kb" / "index.py").read_text(encoding="utf-8")
    start = source.index("def ensure_version_field")
    end = source.index("\ndef ", start + 10)
    body = source[start:end]
    assert "overwrite=True" not in body, body
