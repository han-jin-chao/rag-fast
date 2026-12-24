"""测试 meter_kb.versioning 的版本状态机与持久化。

覆盖：
  · new_version 版本号格式（vYYYYmmdd-HHMMSS）；
  · begin_build → activate 状态流转（building → active，旧 active → retired）；
  · rollback 回到上一个 active；
  · save_state / load_state 往返一致；
  · get_active_version 空状态返回 None；
  · list_versions 排序与字段完整；
  · cleanup 对不存在版本返回 0（不抛异常）。

全部通过 monkeypatch 把 versioning.VERSION_STATE_PATH 指向 tmp_path，
不触碰真实 data/version_state.json；cleanup 用假 Milvus 客户端隔离外部依赖。
"""

from __future__ import annotations

import json
import re
import sys
import types
from datetime import datetime

import pytest

from meter_kb import versioning


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    """把版本状态文件指向 tmp_path，隔离真实 data/version_state.json。"""
    path = tmp_path / "version_state.json"
    monkeypatch.setattr(versioning, "VERSION_STATE_PATH", str(path))
    return path


def _build_and_activate(version, chunk_count=None):
    versioning.begin_build(version)
    versioning.activate(version, chunk_count=chunk_count)


def _by_version():
    return {r["version"]: r for r in versioning.list_versions()}


# ============================ new_version 格式 ============================
def test_new_version_format():
    version = versioning.new_version()
    assert re.fullmatch(r"v\d{8}-\d{6}", version)
    # 去掉前缀后应能按本地时间解析
    parsed = datetime.strptime(version[1:], "%Y%m%d-%H%M%S")
    assert parsed.year >= 2020


def test_new_version_repeatedly_matches_format():
    for _ in range(3):
        assert re.fullmatch(r"v\d{8}-\d{6}", versioning.new_version())


# ============================ begin_build → activate ============================
def test_begin_build_sets_building_status(state_path):
    version = "v20260101-120000"
    versioning.begin_build(version)
    record = _by_version()[version]
    assert record["status"] == versioning.STATUS_BUILDING
    # 尚未激活
    assert versioning.get_active_version() is None


def test_activate_promotes_and_retires_previous(state_path):
    v1, v2 = "v20260201-090000", "v20260301-090000"
    _build_and_activate(v1)
    assert versioning.get_active_version() == v1

    _build_and_activate(v2)
    assert versioning.get_active_version() == v2

    records = _by_version()
    assert records[v2]["status"] == versioning.STATUS_ACTIVE
    assert records[v1]["status"] == versioning.STATUS_RETIRED
    # 同一时刻只有一个 active
    actives = [r["version"] for r in versioning.list_versions() if r["status"] == versioning.STATUS_ACTIVE]
    assert actives == [v2]


def test_activate_records_chunk_count_and_timestamps(state_path):
    version = "v20260401-100000"
    _build_and_activate(version, chunk_count=42)
    record = versioning.list_versions()[0]
    assert record["chunk_count"] == 42
    assert record["created_at"]
    assert record["activated_at"]


def test_activate_unknown_version_creates_active_entry(state_path):
    version = "v20260501-100000"
    versioning.activate(version)
    record = _by_version()[version]
    assert record["status"] == versioning.STATUS_ACTIVE
    assert versioning.get_active_version() == version


# ============================ rollback ============================
def test_rollback_without_history_returns_none(state_path):
    assert versioning.rollback() is None


def test_rollback_returns_to_previous_active(state_path):
    v1, v2 = "v20250101-080000", "v20250201-080000"
    _build_and_activate(v1, chunk_count=10)
    _build_and_activate(v2, chunk_count=20)

    assert versioning.rollback() == v1
    assert versioning.get_active_version() == v1
    records = _by_version()
    assert records[v1]["status"] == versioning.STATUS_ACTIVE
    assert records[v2]["status"] == versioning.STATUS_RETIRED


def test_rollback_is_reversible(state_path):
    v1, v2 = "v20250301-080000", "v20250401-080000"
    _build_and_activate(v1)
    _build_and_activate(v2)
    assert versioning.rollback() == v1
    assert versioning.rollback() == v2
    assert versioning.get_active_version() == v2


# ============================ save_state / load_state 往返 ============================
def test_save_load_roundtrip(state_path):
    _build_and_activate("v20260601-120000", chunk_count=7)
    before = versioning.load_state()
    versioning.save_state(before)
    after = versioning.load_state()
    assert after == before
    # 落盘文件存在且为合法 JSON，内容与内存态一致
    assert state_path.exists()
    assert json.loads(state_path.read_text(encoding="utf-8")) == before


def test_save_state_creates_parent_dir(tmp_path, monkeypatch):
    nested = tmp_path / "a" / "b" / "version_state.json"
    monkeypatch.setattr(versioning, "VERSION_STATE_PATH", str(nested))
    versioning.save_state({"active_version": None, "prev_active": None, "versions": []})
    assert nested.exists()
    # 原子写回不应残留临时文件
    assert not (nested.parent / (nested.name + ".tmp")).exists()


def test_load_state_missing_file_returns_empty(state_path):
    assert not state_path.exists()
    state = versioning.load_state()
    assert state["active_version"] is None
    assert state["prev_active"] is None
    assert state["versions"] == []


def test_load_state_corrupt_file_returns_empty(state_path):
    state_path.write_text("{not valid json", encoding="utf-8")
    state = versioning.load_state()
    assert state == {"active_version": None, "prev_active": None, "versions": []}


def test_load_state_non_dict_returns_empty(state_path):
    state_path.write_text("[1, 2, 3]", encoding="utf-8")
    state = versioning.load_state()
    assert state["versions"] == []
    assert state["active_version"] is None


# ============================ get_active_version 空状态 ============================
def test_get_active_version_none_when_empty(state_path):
    assert versioning.get_active_version() is None


def test_get_active_version_after_activate(state_path):
    version = "v20260701-000000"
    _build_and_activate(version)
    assert versioning.get_active_version() == version


# ============================ list_versions 排序 / 字段完整 ============================
def test_list_versions_empty(state_path):
    assert versioning.list_versions() == []


def test_list_versions_sorted_and_fields_complete(state_path):
    versions = ["v20260601-000001", "v20260701-000002", "v20260801-000003"]
    for i, version in enumerate(versions):
        _build_and_activate(version, chunk_count=i)

    listed = versioning.list_versions()
    # 创建顺序（版本号升序）
    assert [r["version"] for r in listed] == versions
    assert [r["version"] for r in listed] == sorted(r["version"] for r in listed)
    # 字段完整
    for record in listed:
        assert {"version", "status", "chunk_count", "created_at", "activated_at"} <= set(record)
    # 最后一个（最新）为 active
    assert listed[-1]["status"] == versioning.STATUS_ACTIVE


# ============================ cleanup ============================
def _install_fake_index(monkeypatch, client):
    """把 meter_kb.index 替换为只提供 make_milvus_client 的替身模块。"""
    module = types.ModuleType("meter_kb.index")
    module.make_milvus_client = lambda *args, **kwargs: client
    monkeypatch.setitem(sys.modules, "meter_kb.index", module)


def test_cleanup_missing_collection_returns_zero(state_path, monkeypatch):
    class _Client:
        def has_collection(self, collection_name):
            return False

        def close(self):
            pass

    _install_fake_index(monkeypatch, _Client())
    # 集合不存在：返回 0 且不抛异常
    assert versioning.cleanup("v19700101-000000") == 0


def test_cleanup_no_matching_rows_returns_zero(state_path, monkeypatch):
    calls = {}

    class _Client:
        def has_collection(self, collection_name):
            return True

        def query(self, **kwargs):
            calls["query"] = kwargs
            return []

        def delete(self, **kwargs):
            calls["delete"] = kwargs

        def close(self):
            pass

    _install_fake_index(monkeypatch, _Client())
    assert versioning.cleanup("v-nonexistent") == 0
    # 无匹配行时不应触发删除
    assert "delete" not in calls


def test_cleanup_deletes_matching_rows(state_path, monkeypatch):
    calls = {}

    class _Client:
        def has_collection(self, collection_name):
            return True

        def query(self, **kwargs):
            return [{"id": "1"}, {"id": "2"}]

        def delete(self, **kwargs):
            calls["delete"] = kwargs
            return True

        def close(self):
            pass

    _install_fake_index(monkeypatch, _Client())
    assert versioning.cleanup("v20260101-000000") == 2
    assert "delete" in calls