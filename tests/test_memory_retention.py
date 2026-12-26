"""记忆压缩的信息保证率（IRS）回归测试。

背景：滚动摘要的公认缺陷是「摘要的摘要只是转述的转述，精确数字与条款措辞最先被侵蚀」。
本项目的对话里大量出现故障码 / 规约号 / 准确度等级 / 型号 / 阈值，一旦压缩丢失，
后续回答会张冠李戴且用户难以察觉。因此压缩必须可量化「该留的留住了没有」。

覆盖：
  · 五类关键信息抽取（数字 / 编号 / 型号 / 约束 / 结论）
  · 满分、丢数字、丢编号、编造数字、空文本
  · 硬门槛：数字保留率必须 1.0
  · 千分位与大小写归一
  · 缺失补丁生成
"""

from __future__ import annotations

import pytest

from meter_kb.memory.retention import (
    build_missing_patch,
    extract_key_items,
    score_retention,
    summarize_log,
)

# 一段含全部五类信息的对话历史
SAMPLE = (
    "用户确认采用 DTZ1352 型号，准确度等级 0.5S，标准表折算值 1,000 kWh。"
    "故障码 Err-08 表示时钟异常，依据 DL/T 645 规约处理。"
    "注意：不得在带电情况下拆表。"
)


# ============================ 抽取 ============================


def test_extract_numbers_and_normalize():
    items = extract_key_items("标准值 1,000 kWh，误差 0.25%，容量 20")
    assert "1000" in items["numbers"], "千分位必须归一为 1000"
    assert "0.25" in items["numbers"]
    assert "20" in items["numbers"]


def test_sequence_numbers_are_not_key_items():
    """「第 N 轮 / 第 N 条」是序号，不是业务数字，不能被当成关键信息。

    否则 40 轮对话会凭空产生 40 个"数字"，把 number_retention 稀释到不可用。
    """
    items = extract_key_items("第1轮：确认 DTZ1352。第2轮：误差 0.5%。第38轮：继续。")
    assert "0.5" in items["numbers"], "真实业务数字必须保留"
    for seq in ("1", "2", "38"):
        assert seq not in items["numbers"], f"序号 {seq} 不应被当成关键数字"


def test_cache_hash_digits_are_not_key_items():
    """cache_id / 哈希里的十六进制不能当成业务数字，否则补丁会被噪声污染。"""
    items = extract_key_items("早期 3 条消息已归档，cache_id=e39847930b552a19，可调 read_cache 回取。")
    assert "984793" not in items["numbers"]
    assert "39847930" not in items["numbers"]


def test_extract_codes():
    items = extract_key_items(SAMPLE)
    joined = " ".join(items["codes"])
    assert "ERR-08" in joined.upper()
    assert "DL/T 645" in joined.upper() or "645" in joined


def test_extract_entities():
    items = extract_key_items(SAMPLE)
    assert "DTZ1352" in items["entities"]


def test_extract_constraints():
    items = extract_key_items(SAMPLE)
    assert any("不得" in c for c in items["constraints"])


def test_extract_decisions():
    items = extract_key_items(SAMPLE)
    assert any("确认" in d for d in items["decisions"])


def test_extract_empty_text():
    items = extract_key_items("")
    assert all(v == [] for v in items.values())


def test_extract_none_text():
    items = extract_key_items(None)  # type: ignore[arg-type]
    assert all(v == [] for v in items.values())


# ============================ 打分 ============================


def test_full_retention_when_summary_equals_original():
    report = score_retention(SAMPLE, SAMPLE)
    assert report.irs == 1.0
    assert report.retention == 1.0
    assert report.passed is True
    assert report.fabricated_numbers == []


def test_missing_numbers_fails_hard_gate():
    """数字是硬门槛：摘要里丢了数字必须判不通过。"""
    bad = "用户采用了某型号电表，准确度等级符合要求，故障码表示时钟异常，依据规约处理。"
    report = score_retention(SAMPLE, bad)
    assert report.number_retention < 1.0
    assert report.passed is False
    assert any("数字" in r for r in report.reasons)


def test_missing_specific_number_recorded():
    report = score_retention(SAMPLE, SAMPLE.replace("1,000", "若干"))
    assert "numbers" in report.missing
    assert "1000" in report.missing["numbers"]


def test_fabricated_number_detected():
    """摘要里出现原文没有的数字 → fabrication_rate > 0 且不通过。"""
    lying = SAMPLE + " 补充：该表最大电流为 9999 A。"
    report = score_retention(SAMPLE, lying)
    assert report.fabrication_rate > 0
    assert "9999" in report.fabricated_numbers
    assert report.passed is False


def test_partial_retention_score_between_zero_and_one():
    summary = "用户确认采用 DTZ1352 型号。"
    report = score_retention(SAMPLE, summary)
    assert 0.0 <= report.irs <= 1.0
    assert report.retention < 1.0


def test_empty_original_scores_full():
    """原文无关键信息时无从丢失，应视为满分且不失败。"""
    report = score_retention("", "任意摘要")
    assert report.irs == 1.0
    assert report.passed is True


def test_empty_summary_loses_everything():
    report = score_retention(SAMPLE, "")
    assert report.retention == 0.0
    assert report.passed is False


def test_custom_thresholds():
    """门槛可调：放宽后原本不通过的可以过。"""
    bad = "用户采用了某型号电表。"
    strict = score_retention(SAMPLE, bad, min_retention=0.99, number_required=1.0)
    loose = score_retention(SAMPLE, bad, min_retention=0.0, number_required=0.0)
    assert strict.passed is False
    assert loose.passed is True


def test_report_to_dict_shape():
    report = score_retention(SAMPLE, SAMPLE).to_dict()
    for key in (
        "irs",
        "retention",
        "number_retention",
        "code_retention",
        "entity_retention",
        "constraint_retention",
        "decision_retention",
        "fabrication_rate",
        "total_items",
        "kept_items",
        "missing",
        "fabricated_numbers",
        "passed",
        "reasons",
    ):
        assert key in report


# ============================ 缺失补丁 ============================


def test_build_missing_patch_when_failed():
    bad = "用户采用了某型号电表。"
    report = score_retention(SAMPLE, bad)
    items = extract_key_items(SAMPLE)
    patch = build_missing_patch(report, items)
    assert "压缩补充" in patch
    assert "数字" in patch or "编号" in patch


def test_build_missing_patch_empty_when_passed():
    report = score_retention(SAMPLE, SAMPLE)
    items = extract_key_items(SAMPLE)
    assert build_missing_patch(report, items) == ""


@pytest.mark.parametrize("text", ["", "   ", "\n\n"])
def test_whitespace_only(text):
    assert score_retention(text, text).passed is True


# ============================ 语义等价：同义词归一 + 近义匹配 ============================


def test_synonym_decision_is_not_lost():
    """「确认采用」被摘要写成「选定使用」不算丢失（同义词归一）。"""
    report = score_retention(
        "用户确认采用 DTZ1352 型号。",
        "## 已确认事实\n选定使用 DTZ1352 型号。",
    )
    assert report.decision_retention == 1.0
    assert report.missing == {}


def test_synonym_constraint_is_not_lost():
    """「不得」被摘要写成「禁止」不算丢失。"""
    report = score_retention(
        "注意：不得在带电情况下拆表。",
        "## 约束与否定\n禁止在带电情况下拆表。",
    )
    assert report.constraint_retention == 1.0


def test_paraphrase_match_is_recorded():
    """语序变化导致逐字 / 前缀都命中不了时，走近义层并逐条记录，便于审计。"""
    report = score_retention(
        "ai: 现场校验时不得跳过自检步骤。",
        "## 约束与否定\n自检步骤禁止省略。",
    )
    assert report.constraint_retention == 1.0
    assert "不得跳过自检步骤" in report.paraphrase_matched


def test_paraphrase_does_not_forgive_unrelated_constraint():
    """语义无关的约束不能被近义层放水。"""
    report = score_retention("ai: 不得跳过自检步骤。", "必须双人复核。")
    assert report.constraint_retention == 0.0
    assert report.paraphrase_matched == []


def test_paraphrase_never_applies_to_codes():
    """编号 / 等级必须逐字一致：约束里的 0.5S 被改写成 1.0 仍要判丢。"""
    report = score_retention(
        "不得使用 0.5S 级以下的表。",
        "不得使用 1.0 级以下的表。",
        min_retention=0.0,
        number_required=0.0,
    )
    assert "0.5S" in report.missing.get("codes", [])
    assert report.paraphrase_matched == []


# ============================ 可观测：日志聚合 ============================


def _rec(**kw) -> dict:
    base = {
        "action": "ok",
        "compress_level": "L2_STRUCTURED",
        "irs": 0.95,
        "strict_irs": 0.9,
        "summary_chars": 1200,
        "latency_ms": 800,
        "input_chars": 4000,
        "summary_capped": False,
        "summarizer_ok": True,
        "paraphrase_matched": [],
    }
    base.update(kw)
    return base


def test_summarize_log_counts_actions_and_levels():
    out = summarize_log(
        [
            _rec(),
            _rec(action="fallback"),
            _rec(action="patched", compress_level="L4_CACHED"),
        ]
    )
    assert out["records"] == 3
    assert out["by_action"] == {"ok": 1, "fallback": 1, "patched": 1}
    assert out["by_level"]["L2_STRUCTURED"] == 2
    assert out["fallback_rate"] == pytest.approx(1 / 3, abs=1e-3)


def test_summarize_log_sawtooth_drops():
    """输入长度「爬升→压缩回落」应被计为有效压缩次数。"""
    out = summarize_log(
        [
            _rec(input_chars=4000),
            _rec(input_chars=1500),
            _rec(input_chars=5000),
            _rec(input_chars=2000),
        ]
    )
    assert out["sawtooth"]["drops"] == 2
    assert out["prompt_chars_series"] == [4000, 1500, 5000, 2000]


def test_summarize_log_summary_cap_and_failures():
    out = summarize_log(
        [
            _rec(summary_chars=9000, summary_capped=True),
            _rec(
                action="summarizer_failed",
                summarizer_ok=False,
                irs=None,
                summary_chars=0,
            ),
        ]
    )
    assert out["summary_chars"]["over_cap"] == 1
    assert out["failures"] == 1
    assert out["irs"]["avg"] == 0.95  # 失败记录无 irs，不参与均值
    assert out["irs"]["median"] == 0.95


def test_summarize_log_avg_vs_median():
    """avg 是算术平均，median 是中位数——两者不能混用（此前只有中位数却叫 avg）。"""
    out = summarize_log([_rec(irs=1.0), _rec(irs=0.9), _rec(irs=0.5)])
    assert out["irs"]["avg"] == pytest.approx(0.8, abs=1e-3)
    assert out["irs"]["median"] == 0.9
    assert out["irs"]["min"] == 0.5


def test_summarize_log_empty():
    out = summarize_log([])
    assert out["records"] == 0
    assert out["irs"]["avg"] is None
    assert out["fallback_rate"] == 0.0
