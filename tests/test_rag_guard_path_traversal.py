"""测试 routers.rag_guard._resolve_file：/parse 接口的路径穿越防护。

修复前：绝对路径直接放行、相对路径不做 `..` 归一化校验 → 可读任意磁盘文件（P1）。
修复后：解析结果必须位于根目录（docs_dir or DOCS_DIR）内，否则抛 ValueError。

ai-service 不在 pytest 的 pythonpath 里，这里自行 sys.path.insert；
identity 用最小替身注入，避免导入链触碰真实依赖。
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

if "identity" not in sys.modules:
    identity_stub = types.ModuleType("identity")
    identity_stub.current_principal = lambda *args, **kwargs: None
    sys.modules["identity"] = identity_stub

from routers import rag_guard  # noqa: E402


@pytest.fixture
def docs_env(tmp_path, monkeypatch):
    """造 docs/ 与 docs 外的 secret.txt，并把 DOCS_DIR 指向 docs。"""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("hello", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET", encoding="utf-8")
    monkeypatch.setattr(rag_guard, "DOCS_DIR", str(docs))
    return docs, secret


def test_reject_parent_traversal(docs_env):
    """相对路径 `..` 越界必须拒绝。"""
    with pytest.raises(ValueError, match="文件路径必须在知识库目录内"):
        rag_guard._resolve_file("../../secret.txt")


def test_reject_absolute_outside_docs(docs_env):
    """绝对路径指向 docs 之外必须拒绝。"""
    _docs, secret = docs_env
    with pytest.raises(ValueError, match="文件路径必须在知识库目录内"):
        rag_guard._resolve_file(str(secret))


def test_relative_inside_docs(docs_env):
    """正常相对路径解析到 docs 内（文件不要求存在）。"""
    docs, _secret = docs_env
    assert rag_guard._resolve_file("a.md") == (docs / "a.md").resolve()


def test_normalized_parent_stays_inside(docs_env):
    """`sub/../a.md` 归一化后仍在 docs 内，返回 docs/a.md。"""
    docs, _secret = docs_env
    assert rag_guard._resolve_file("sub/../a.md") == (docs / "a.md").resolve()
