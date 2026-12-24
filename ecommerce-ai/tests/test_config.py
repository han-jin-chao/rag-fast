"""ecom_kb.config 配置中心测试。

覆盖：检索模式常量、frozen 配置对象、角色映射、默认常量、_env 环境变量覆盖、
以及运行时配置 effective_config / apply_runtime_config / save_runtime_config /
load_runtime_config 的热更新与落盘/加载（用 tmp_path 隔离，不触碰真实 data 目录）。
"""

from __future__ import annotations

import dataclasses
import json

import pytest

import ecom_kb.config as config


# ---------------------------- 静态配置 ---------------------------- #
def test_retrieve_modes_values():
    fast = config.RETRIEVE_MODES["fast"]
    deep = config.RETRIEVE_MODES["deep"]
    assert (fast.retrieve_top_k, fast.use_rerank, fast.rerank_top_k) == (5, False, 0)
    assert (deep.retrieve_top_k, deep.use_rerank, deep.rerank_top_k) == (40, True, 15)


def test_retrieve_config_is_frozen():
    cfg = config.RETRIEVE_MODES["fast"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.retrieve_top_k = 999  # type: ignore[misc]


def test_agent_roles_mapping():
    assert set(config.AGENT_ROLES) == {"supervisor", "service", "material", "assess", "product"}


def test_default_constants():
    assert config.DEFAULT_THREAD_ID == "default"
    assert config.MAX_TOOL_CALLS == 8
    assert isinstance(config.MCP_ENABLED, bool)
    assert config.CLUSTER_DEFAULT_STRATEGY in ("round_robin", "weighted_random", "least_used")
    assert config.EMBEDDING_DIM == 1024


def test_env_helper_default_and_override(monkeypatch):
    assert config._env("SURELY_UNSET_KEY_123", "fallback") == "fallback"
    monkeypatch.setenv("SURELY_UNSET_KEY_123", "from-env")
    assert config._env("SURELY_UNSET_KEY_123", "fallback") == "from-env"


# ---------------------------- effective_config ---------------------------- #
def test_effective_config_structure():
    eff = config.effective_config()
    assert set(eff) >= {"chat", "embedding", "rerank", "agent", "mcp", "retrieve_modes", "path"}
    assert eff["chat"]["model"] == config.CHAT["model"]
    assert eff["agent"]["max_tool_calls"] == config.MAX_TOOL_CALLS
    assert eff["retrieve_modes"]["deep"]["use_rerank"] is True


# ---------------------------- apply_runtime_config ---------------------------- #
def test_apply_runtime_config_chat_override(restore_config):
    changed = config.apply_runtime_config({"chat": {"temperature": 0.5}})
    assert "chat.temperature" in changed
    assert config.CHAT["temperature"] == 0.5
    assert config.effective_config()["chat"]["temperature"] == 0.5


def test_apply_runtime_config_scalar_override(restore_config):
    before = config.MAX_TOOL_CALLS
    changed = config.apply_runtime_config({"agent": {"max_tool_calls": 3}})
    assert "agent.max_tool_calls" in changed
    assert config.MAX_TOOL_CALLS == 3
    assert config.effective_config()["agent"]["max_tool_calls"] == 3
    assert before != 3


def test_apply_runtime_config_invalid_type_skipped(restore_config):
    before = config.MAX_TOOL_CALLS
    changed = config.apply_runtime_config({"agent": {"max_tool_calls": "not-a-number"}})
    assert "agent.max_tool_calls" not in changed
    assert config.MAX_TOOL_CALLS == before


def test_apply_runtime_config_empty_patch_is_noop():
    before = dict(config.CHAT)
    assert config.apply_runtime_config({}) == []
    assert config.CHAT == before


def test_apply_runtime_config_deep_merge_keeps_other_keys(restore_config):
    before_model = config.CHAT["model"]
    config.apply_runtime_config({"chat": {"temperature": 0.9}})
    assert config.CHAT["temperature"] == 0.9
    assert config.CHAT["model"] == before_model  # 未被覆盖


# ---------------------------- save / load ---------------------------- #
def test_load_missing_file_returns_empty(tmp_config_path):
    assert not tmp_config_path.exists()
    assert config.load_runtime_config() == {}


def test_load_corrupt_file_returns_empty(tmp_config_path):
    tmp_config_path.write_text("{not valid json", encoding="utf-8")
    assert config.load_runtime_config() == {}


def test_save_runtime_config_writes_and_applies(tmp_config_path, restore_config):
    merged = config.save_runtime_config({"chat": {"temperature": 0.7}})
    assert tmp_config_path.exists()
    assert merged["chat"]["temperature"] == 0.7
    assert config.CHAT["temperature"] == 0.7
    on_disk = json.loads(tmp_config_path.read_text(encoding="utf-8"))
    assert on_disk["chat"]["temperature"] == 0.7


def test_save_runtime_config_merges_multiple_calls(tmp_config_path, restore_config):
    config.save_runtime_config({"chat": {"temperature": 0.6}})
    config.save_runtime_config({"mcp": {"cluster_log_max": 5}})
    on_disk = json.loads(tmp_config_path.read_text(encoding="utf-8"))
    assert on_disk["chat"]["temperature"] == 0.6
    assert on_disk["mcp"]["cluster_log_max"] == 5


def test_load_after_save_roundtrip(tmp_config_path, restore_config):
    config.save_runtime_config({"embedding": {"dim": 512}})
    loaded = config.load_runtime_config()
    assert loaded["embedding"]["dim"] == 512
    assert config.EMBEDDING["dim"] == 512


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))