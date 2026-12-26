"""配置中心闭环回归：所有 _RUNTIME_SECTIONS 必须可写、可生效、可回显，且密钥脱敏。"""

from __future__ import annotations

import copy
import json

import pytest

import meter_kb.config as cfg


def test_effective_config_redacts_secrets():
    data = cfg.effective_config()
    assert data["chat"]["api_key"].startswith("***")
    assert data["embedding"]["api_key"].startswith("***")
    assert data["token"]["lite_api_key"].startswith("***")
    # 非密钥字段不能被误伤
    assert data["chat"]["model"] == cfg.CHAT["model"]


def test_effective_config_keeps_plain_redis_url():
    data = cfg.effective_config()
    assert "redis_url" in data["quota"]
    assert not data["quota"]["redis_url"].startswith("***")


def test_save_runtime_config_ignores_masked_values(runtime_config_path):
    original = cfg.CHAT["api_key"]
    cfg.save_runtime_config({"chat": {"api_key": "***abcd"}})
    assert cfg.CHAT["api_key"] == original
    saved = json.loads(runtime_config_path.read_text(encoding="utf-8"))
    assert "chat" not in saved


@pytest.mark.parametrize(
    "section",
    [
        "quota", "agent_failure", "agent_tiering", "agent_concurrency", "web",
        "parent_child", "context_compress", "memory_compact",
    ],
)
def test_runtime_section_applies_and_echoes(section, runtime_config_path):
    """每个段都必须真正进入 apply_runtime_config，并在 effective_config 回显。"""
    fields = cfg.CONFIG_SCHEMA[section]["fields"]
    key = fields[0]["key"]
    sample = True if fields[0]["type"] == "boolean" else 1

    quota_snapshot = copy.deepcopy(cfg.QUOTA)
    try:
        changed = cfg.apply_runtime_config({section: {key: sample}})
        assert f"{section}.{key}" in changed, f"{section} 段未生效"
        echoed = cfg.effective_config()
        assert section in echoed
        assert key in echoed[section]
    finally:
        cfg.QUOTA.clear()
        cfg.QUOTA.update(quota_snapshot)
