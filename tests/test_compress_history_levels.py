"""历史对话分级压缩（L0~L5）的层级覆盖测试。

背景：`_compress_history` 原来只实现了 L0（原样）和 L3（抽取式摘要）两条分支，
L1 清洗 / L2 结构化 / L4 缓存 / L5 截断从未被触发——属于「有分级框架、没走分级」。

本文件逐层构造输入，确保六个层级都能被真实命中，并锁住两条行业规范：
  · 按**完整消息组**裁剪，不切碎单条消息（Microsoft Agent Framework compaction）；
  · 一组都放不下时**跳过压缩**、保留原文，而不是硬截断。
"""

from __future__ import annotations

import pytest

from meter_kb.context_compressor import (
    SUMMARY_TARGET,
    CompressionLevel,
    compress_history,
)

# 构造一条消息（human/ai 交替），长度可控
def _line(i: int, size: int = 40) -> str:
    role = "human" if i % 2 == 0 else "ai"
    body = f"第{i}轮对话内容" + "。" * (size // 2)
    return f"{role}: {body}"


def _history(n: int, size: int = 40) -> str:
    return "\n".join(_line(i, size) for i in range(n))


# ============================ L0：原样 ============================


def test_l0_when_within_budget():
    text = _history(3, 20)
    result = compress_history(text, budget=len(text) + 100)
    assert result["level"] == CompressionLevel.L0_RAW.value
    assert result["text"] == text
    assert result["ratio"] == 1.0


def test_l0_when_empty():
    result = compress_history("", budget=100)
    assert result["level"] == CompressionLevel.L0_RAW.value
    assert result["text"] == ""


# ============================ L1：清洗后达标 ============================


def test_l1_when_cleaning_is_enough():
    # 原文必须超预算（否则 L0 先命中）；大量空行 + 分隔线，清洗后即可落入预算
    text = "\n\n\n" + "\n---\n".join(_line(i, 20) for i in range(8)) + "\n\n\n"
    budget = 200
    assert len(text) > budget
    result = compress_history(text, budget=budget)
    assert result["level"] == CompressionLevel.L1_CLEAN.value
    assert len(result["text"]) <= budget
    assert "---" not in result["text"]


# ============================ L2：按完整消息组保留最近轮次 ============================


def test_l2_keeps_recent_groups_within_budget():
    text = _history(20, 60)  # 20 条，每条 ~70 字符
    budget = 300
    result = compress_history(text, budget=budget)
    assert result["level"] == CompressionLevel.L2_STRUCTURED.value
    # 保留的必须是「完整的消息行」，不能是被切开的半条
    kept_lines = [ln for ln in result["text"].split("\n") if ln.startswith(("human:", "ai:"))]
    assert kept_lines, "至少要保留一条完整消息"
    # 保留的是最近轮次：最后一条消息必须是原文最后一条
    assert kept_lines[-1] == _line(19, 60)
    assert any(n.startswith("kept_recent_groups=") for n in result["notes"])


def test_l2_archives_dropped_groups(tmp_path, monkeypatch):
    """L2 裁掉的早期轮次必须落盘可回取（restorable offloading）。"""
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache_l2"))
    text = _history(30, 60)
    result = compress_history(text, budget=300, allow_cache=True)
    assert result["level"] == CompressionLevel.L2_STRUCTURED.value
    assert result["cache_id"], "被裁掉的部分必须有 cache_id 才能回取"
    assert "read_cache" in result["text"]
    assert "archived_dropped" in result["notes"]


def test_l2_never_splits_a_message():
    """即使某条消息很长，也不能出现被截断的半条。"""
    long_line = "human: " + "很长的消息内容" * 30
    text = long_line + "\n" + _line(1, 20)
    result = compress_history(text, budget=120)
    # 预算小于任一整条 → 应跳过（L0），而不是切碎
    assert result["level"] in (
        CompressionLevel.L0_RAW.value,
        CompressionLevel.L2_STRUCTURED.value,
    )
    for line in result["text"].split("\n"):
        if not line.strip():
            continue
        # 允许 L2 追加的归档提示行
        if line.startswith("[早期") or line.startswith("cache_id=") or "read_cache" in line:
            continue
        assert line.startswith(("human:", "ai:")), f"出现被切碎的消息：{line[:40]}"


def test_skips_when_no_group_fits():
    """一组都放不下 → 跳过压缩、保留原文（规范要求），不能硬截断。"""
    text = "human: " + "超长消息" * 200  # 单条 800+ 字符
    result = compress_history(text, budget=50)
    assert result["level"] == CompressionLevel.L0_RAW.value
    assert "skipped_no_group_fits" in result["notes"]
    assert result["text"] == text


# ============================ L3：抽取式摘要 ============================


def test_l3_summary_when_structure_not_enough():
    """没有消息组结构（纯散文）且超长 → 走抽取式摘要。"""
    text = "。".join(f"这是第{i}句关于电表检定与误差判定的说明" for i in range(200))
    budget = 400
    result = compress_history(text, budget=budget)
    assert result["level"] in (
        CompressionLevel.L3_SUMMARY.value,
        CompressionLevel.L4_CACHED.value,
    )
    assert len(result["text"]) <= budget + 200  # 允许附缓存提示


# ============================ L4：落盘缓存 ============================


def test_l4_cache_when_ratio_below_half(tmp_path, monkeypatch):
    """压缩比 < 0.5 时应把原文落盘并给出 cache_id。"""
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache"))
    text = "。".join(f"第{i}句：电表在参比条件下的基本误差限与判定规则说明" for i in range(300))
    result = compress_history(text, budget=600, allow_cache=True)
    assert result["level"] == CompressionLevel.L4_CACHED.value
    assert result["cache_id"]
    assert "read_cache" in result["text"]


def test_l4_disabled_keeps_l3(tmp_path, monkeypatch):
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache2"))
    text = "。".join(f"第{i}句：电表基本误差限说明" for i in range(300))
    result = compress_history(text, budget=600, allow_cache=False)
    assert result["level"] != CompressionLevel.L4_CACHED.value
    assert result["cache_id"] is None


# ============================ L5：子 Agent 建议 / 硬截断 ============================


def test_l5_suggests_subagent_for_huge_input(tmp_path, monkeypatch):
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache3"))
    text = "。".join(f"第{i}句：超长对话历史中的电表检定说明" for i in range(3000))
    result = compress_history(text, budget=800, allow_cache=False)
    assert "suggest_subagent" in result["notes"]


# ============================ L5：真隔离（早期折叠为结果摘要 + 指针） ============================


def _huge_history(n: int = 200, size: int = 400) -> str:
    """构造超过 SUBAGENT_THRESHOLD（40000 字符）的消息组历史。"""
    return _history(n, size)


def test_l5_isolates_early_groups(tmp_path, monkeypatch):
    """超长历史必须真隔离：早期消息折叠成结果摘要 + 可回取指针，而不是只打标记。"""
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache_l5"))
    text = _huge_history()
    assert len(text) > cc.SUBAGENT_THRESHOLD
    result = compress_history(text, budget=2000)
    assert result["level"] == CompressionLevel.L5_SUBAGENT.value
    assert any(n.startswith("isolated_early_groups=") for n in result["notes"])
    assert "早期结果摘要" in result["text"]
    assert result["cache_id"], "隔离必须留下确定性指针，否则早期内容等于真丢失"
    assert "read_cache" in result["text"]
    assert "archived_pointer" in result["notes"]


def test_l5_isolation_keeps_recent_groups_intact(tmp_path, monkeypatch):
    """隔离后仍不能切碎单条消息：正文里除标记行外，每行都必须是完整消息。"""
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache_l5b"))
    result = compress_history(_huge_history(), budget=2000)
    assert _line(199, 400) in result["text"], "最近一条消息必须原样保留"
    for line in result["text"].split("\n"):
        if not line.strip():
            continue
        if line.startswith(("[已隔离", "早期结果摘要", "原文已缓存")):
            continue
        assert line.startswith(("human:", "ai:")), f"出现被切碎的消息：{line[:40]}"


@pytest.mark.parametrize("budget", [800, 1500, 3000, 6000])
def test_l5_isolation_respects_budget(tmp_path, monkeypatch, budget):
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / f"cache_l5_{budget}"))
    result = compress_history(_huge_history(), budget=budget)
    assert result["level"] == CompressionLevel.L5_SUBAGENT.value
    assert len(result["text"]) <= budget


def test_l5_isolation_without_cache(tmp_path, monkeypatch):
    """关闭缓存时指针退化为「归档层可回取」，不能谎称有 cache_id。"""
    import meter_kb.context_compressor as cc

    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "cache_l5c"))
    result = compress_history(_huge_history(), budget=2000, allow_cache=False)
    assert result["level"] == CompressionLevel.L5_SUBAGENT.value
    assert result["cache_id"] is None
    assert "archived_pointer" not in result["notes"]
    assert "原文已归档" in result["text"]


def test_l5_prose_is_not_treated_as_groups():
    """纯散文没有 role 前缀，不能当消息组隔离；仍走摘要 + suggest_subagent。"""
    text = "。".join(f"第{i}句：超长对话历史中的电表检定说明" for i in range(3000))
    assert len(text) > 40000
    result = compress_history(text, budget=800, allow_cache=False)
    assert result["level"] != CompressionLevel.L5_SUBAGENT.value
    assert "suggest_subagent" in result["notes"]
    assert not any(n.startswith("isolated_early_groups=") for n in result["notes"])


def test_l5_isolation_degrades_when_nothing_fits():
    """预算小到连一条消息都放不下时，隔离让位给「跳过压缩」，不能硬切。"""
    long_line = "human: " + "很长的消息内容" * 200  # 单条 ~1000 字符
    text = "\n".join([long_line] * 60)  # 远超 SUBAGENT_THRESHOLD
    assert len(text) > 40000
    result = compress_history(text, budget=600, allow_cache=False)
    assert result["level"] == CompressionLevel.L0_RAW.value
    assert "skipped_no_group_fits" in result["notes"]


# ============================ 预算口径 ============================


def test_default_budget_is_twenty_percent_with_floor():
    """默认预算 = 原文 20%，下限 2000 字符（Hermes Agent _SUMMARY_RATIO）。"""
    text = _history(100, 60)  # 远超 2000
    result = compress_history(text)  # 不传 budget
    assert result["compressed_chars"] <= max(2000, int(len(text) * 0.20)) + 200


def test_budget_never_negative():
    text = _history(5, 30)
    result = compress_history(text, budget=-10)
    assert isinstance(result["text"], str)


# ============================ 返回契约 ============================


def test_result_contract_keys():
    result = compress_history(_history(5, 30), budget=500)
    for key in (
        "level",
        "text",
        "ratio",
        "original_chars",
        "compressed_chars",
        "notes",
        "cache_id",
    ):
        assert key in result


def test_all_levels_are_distinct_enum_values():
    values = {lv.value for lv in CompressionLevel}
    assert values == {
        "L0_RAW",
        "L1_CLEAN",
        "L2_STRUCTURED",
        "L3_SUMMARY",
        "L4_CACHED",
        "L5_SUBAGENT",
    }


@pytest.mark.parametrize("text", ["", "\n\n", "   "])
def test_blank_inputs(text):
    result = compress_history(text, budget=100)
    assert result["level"] == CompressionLevel.L0_RAW.value


def test_summary_target_constant_is_positive():
    assert SUMMARY_TARGET > 0
