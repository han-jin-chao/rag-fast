"""测试 meter_kb.config 的运行时配置读写与生效。

覆盖 effective_config / apply_runtime_config / save_runtime_config /
load_runtime_config，使用 tmp_path 隔离运行时配置文件，并验证深合并、
类型转换、白名单与损坏文件兜底。
"""

import json

import meter_kb.config as config


def test_effective_config_structure():
    cfg = config.effective_config()
    for key in (
        "chat",
        "embedding",
        "rerank",
        "rag",
        "parent_child",
        "token",
        "ragas",
        "agent",
        "web",
        "schema",
        "path",
    ):
        assert key in cfg
    assert set(cfg["rag"]) == {"fast", "deep"}
    assert (
        cfg["rag"]["deep"]["retrieve_top_k"]
        == config.RETRIEVE_MODES["deep"].retrieve_top_k
    )
    assert cfg["schema"] is config.CONFIG_SCHEMA


def test_apply_runtime_config_empty_patch():
    assert config.apply_runtime_config({}) == []


def test_apply_runtime_config_chat_and_effective(monkeypatch):
    monkeypatch.setitem(config.CHAT, "temperature", 0.5)
    changed = config.apply_runtime_config(
        {"chat": {"temperature": 0.9, "thinking": True}}
    )
    assert changed == ["chat.temperature", "chat.thinking"]
    assert config.CHAT["temperature"] == 0.9
    assert config.CHAT["thinking"] is True
    assert config.effective_config()["chat"]["temperature"] == 0.9


def test_apply_runtime_config_rag_rebuilds_retrieve_config():
    changed = config.apply_runtime_config(
        {
            "rag": {
                "deep": {
                    "retrieve_top_k": "30",
                    "use_rerank": "false",
                    "rerank_top_k": "10",
                }
            }
        }
    )
    assert changed == ["rag.deep"]
    deep = config.RETRIEVE_MODES["deep"]
    assert deep.retrieve_top_k == 30
    assert deep.use_rerank is False
    assert deep.rerank_top_k == 10
    # 未提及的模式保持不变
    assert config.RETRIEVE_MODES["fast"].retrieve_top_k == 15


def test_apply_runtime_config_agent_and_web(monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_CALLS", 8)
    monkeypatch.setattr(config, "AGENT_BACKEND", "deep")
    monkeypatch.setattr(config, "SEARXNG_BASE_URL", "http://old")
    monkeypatch.setattr(config, "OUT_OF_DOMAIN_MIN_SCORE", 0.3)

    changed = config.apply_runtime_config(
        {
            "agent": {
                "max_tool_calls": 12,
                "backend": "react",
                "system_prompt": "新提示词",
            },
            "web": {
                "searxng_base_url": "http://new/",
                "out_of_domain_min_score": "0.5",
            },
        }
    )
    assert "agent.max_tool_calls" in changed
    assert "agent.backend" in changed
    assert "web.searxng_base_url" in changed
    assert config.MAX_TOOL_CALLS == 12
    assert config.AGENT_BACKEND == "react"
    assert config.SYSTEM_PROMPT == "新提示词"
    assert config.SEARXNG_BASE_URL == "http://new"
    assert config.OUT_OF_DOMAIN_MIN_SCORE == 0.5


def test_apply_runtime_config_ignores_unknown_sections_and_bad_backend():
    assert config.apply_runtime_config({"unknown": {"x": 1}}) == []
    assert config.apply_runtime_config({"agent": {"backend": "not-a-backend"}}) == []
    assert config.AGENT_BACKEND in ("deep", "react")


def test_save_runtime_config_merges_and_persists(runtime_config_path):
    first = config.save_runtime_config(
        {"chat": {"temperature": 1.1}, "unknown": {"x": 1}}
    )
    assert first == {"chat": {"temperature": 1.1}}
    assert runtime_config_path.exists()

    second = config.save_runtime_config({"chat": {"thinking": True}})
    assert second == {"chat": {"temperature": 1.1, "thinking": True}}
    assert config.CHAT["temperature"] == 1.1
    assert config.CHAT["thinking"] is True

    on_disk = json.loads(runtime_config_path.read_text(encoding="utf-8"))
    assert on_disk == second


def test_load_runtime_config_missing_corrupt_and_non_dict(tmp_path):
    missing = tmp_path / "missing.json"
    assert config.load_runtime_config(str(missing)) == {}

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{bad", encoding="utf-8")
    assert config.load_runtime_config(str(corrupt)) == {}

    list_file = tmp_path / "list.json"
    list_file.write_text("[1, 2]", encoding="utf-8")
    assert config.load_runtime_config(str(list_file)) == {}

    good = tmp_path / "good.json"
    good.write_text(json.dumps({"chat": {"temperature": 0.2}}), encoding="utf-8")
    assert config.load_runtime_config(str(good)) == {"chat": {"temperature": 0.2}}