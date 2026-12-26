"""测试 meter_kb.context_compressor：常量阈值 / 清洗 / 结构化 / 预算分配 / 分层压缩 / 缓存。

覆盖：
  · 常量口径（4000/12000/24000/6000/1200/40000/800 与 CTX_SPLIT 三项和为 1.0）；
  · strip_noise：HTML 剥离 script/style/nav、纯文本压缩空行；
  · structure_text：Markdown 标题/表格/段落、纯文本按空行分段；
  · allocate_budget：0.6/0.25/0.15 分配、per_tool=min(6000, tool)；
  · compress_tool_output：L0 原样、超长 HTML 至少 L1、>40000 建议子 Agent、
    压缩比<0.5 落盘缓存、超硬上限硬截断；
  · compress_context：within_budget 且 total_chars ≤ CTX_BUDGET_TOTAL；
  · write_cache/read_cache round-trip 与 offset/limit；
  · second_pass_compress：超长输入压缩到 SUBAGENT_RETURN_LIMIT 内；
  · 边界：空串、None、纯表格、无段落。

所有落盘写入通过 monkeypatch CACHE_DIR 到 tmp_path 隔离，不污染真实 data/ 目录。
"""

from __future__ import annotations

import pytest

cc = pytest.importorskip("meter_kb.context_compressor")

from meter_kb.context_compressor import (  # noqa: E402
    CACHE_DIR,
    CTX_BUDGET_TOTAL,
    CTX_SPLIT,
    SINGLE_TOOL_BUDGET,
    SUBAGENT_RETURN_LIMIT,
    SUBAGENT_THRESHOLD,
    SUMMARY_TARGET,
    TOOL_OUTPUT_HARD_LIMIT,
    TOOL_OUTPUT_SOFT_LIMIT,
    CompressionLevel,
    allocate_budget,
    compress_context,
    compress_tool_output,
    read_cache,
    second_pass_compress,
    strip_noise,
    structure_text,
    write_cache,
)


@pytest.fixture(autouse=True)
def _isolate_cache(tmp_path, monkeypatch):
    """把缓存目录指向 tmp_path，隔离所有落盘写入。"""
    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "tool_cache"))


def _huge_html() -> str:
    """构造超长 HTML：正文极短、script 噪音极多，压缩比远小于 0.5。"""
    head = "<html><body><nav>导航菜单</nav>"
    script = "<script>" + ("var a = 1;\n" * 4000) + "</script>"
    tail = "<p>电能表误差检定说明正文内容。</p></body></html>"
    return head + script + tail


def _long_plain(repeat: int) -> str:
    """构造超长纯文本（无噪音）。"""
    return "电表计量误差与检定说明。" * repeat


# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
def test_constants_values():
    assert TOOL_OUTPUT_SOFT_LIMIT == 4000
    assert TOOL_OUTPUT_HARD_LIMIT == 12000
    assert CTX_BUDGET_TOTAL == 24000
    assert SINGLE_TOOL_BUDGET == 6000
    assert SUMMARY_TARGET == 1200
    assert SUBAGENT_THRESHOLD == 40000
    assert SUBAGENT_RETURN_LIMIT == 800
    assert CACHE_DIR == "data/tool_cache"


def test_ctx_split_sums_to_one():
    assert set(CTX_SPLIT) == {"retrieval", "tool", "history"}
    assert CTX_SPLIT["retrieval"] == pytest.approx(0.60)
    assert CTX_SPLIT["tool"] == pytest.approx(0.25)
    assert CTX_SPLIT["history"] == pytest.approx(0.15)
    assert sum(CTX_SPLIT.values()) == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# strip_noise
# --------------------------------------------------------------------------- #
def test_strip_noise_html():
    html = (
        "<html><head><script>alert('x')</script>"
        "<style>.a{color:red}</style></head><body>"
        "<nav>导航栏</nav><p>正文内容</p></body></html>"
    )
    out = strip_noise(html, kind="html")
    assert "alert" not in out
    assert "color:red" not in out
    assert "导航栏" not in out
    assert "正文内容" in out


def test_strip_noise_text_blank_lines():
    out = strip_noise("第一段\n\n\n\n\n第二段", kind="text")
    assert out == "第一段\n\n第二段"


# --------------------------------------------------------------------------- #
# structure_text
# --------------------------------------------------------------------------- #
def test_structure_text_markdown():
    md = (
        "# 标题\n\n段落一内容\n\n## 小节\n\n段落二内容\n\n"
        "| 列A | 列B |\n| --- | --- |\n| 1 | 2 |"
    )
    s = structure_text(md)
    assert "标题" in s["headings"]
    assert "小节" in s["headings"]
    assert len(s["tables"]) == 1
    assert s["tables"][0]["rows"] == 2
    texts = [p["text"] for p in s["paragraphs"]]
    assert any("段落一内容" in t for t in texts)
    assert any("段落二内容" in t for t in texts)


def test_structure_text_plain_paragraphs():
    s = structure_text("第一段内容\n\n第二段内容")
    assert len(s["paragraphs"]) == 2
    assert s["headings"] == []
    assert s["title"] == "第一段内容"


# --------------------------------------------------------------------------- #
# allocate_budget
# --------------------------------------------------------------------------- #
def test_allocate_budget_default():
    b = allocate_budget()
    assert b["total"] == 24000
    assert b["retrieval"] == 14400
    assert b["tool"] == 6000
    assert b["history"] == 3600
    assert b["per_tool"] == 6000
    assert b["retrieval"] + b["tool"] + b["history"] == b["total"]


def test_allocate_budget_custom_and_cap():
    b = allocate_budget(10000)
    assert b["retrieval"] == 6000
    assert b["tool"] == 2500
    assert b["history"] == 1500
    assert b["per_tool"] == 2500
    # 单工具上限被 SINGLE_TOOL_BUDGET 封顶
    b2 = allocate_budget(40000)
    assert b2["tool"] == 10000
    assert b2["per_tool"] == SINGLE_TOOL_BUDGET


# --------------------------------------------------------------------------- #
# compress_tool_output
# --------------------------------------------------------------------------- #
def test_compress_tool_output_short_raw():
    res = compress_tool_output("短文本")
    assert res.level is CompressionLevel.L0_RAW
    assert res.text == "短文本"
    assert res.original_chars == 3
    assert res.ratio == pytest.approx(1.0)


def test_compress_tool_output_long_html():
    raw = _huge_html()
    res = compress_tool_output(raw, kind="html")
    assert res.level is not CompressionLevel.L0_RAW
    assert res.ratio < 1.0
    assert res.compressed_chars < res.original_chars


def test_compress_tool_output_subagent_note():
    raw = _long_plain(3400)  # 40800 字符，> 40000
    assert len(raw) > SUBAGENT_THRESHOLD
    res = compress_tool_output(raw, kind="text")
    assert "suggest_subagent" in res.notes


def test_compress_tool_output_cache():
    res = compress_tool_output(_huge_html(), kind="html")
    assert res.cache_id is not None
    assert res.cache_id != ""
    assert res.level is CompressionLevel.L4_CACHED


def test_compress_tool_output_hard_truncated():
    raw = _long_plain(1200)  # 15600 字符，清洗后仍超硬上限
    res = compress_tool_output(raw, kind="text", budget=20000)
    assert "hard_truncated" in res.notes
    assert len(res.text) == TOOL_OUTPUT_HARD_LIMIT


# --------------------------------------------------------------------------- #
# compress_context
# --------------------------------------------------------------------------- #
def test_compress_context_within_budget():
    parts = {
        "retrieval": "电能表误差检定说明。" * 2000,
        "tool": "工具输出内容。" * 2000,
        "history": "历史对话内容。" * 2000,
    }
    ctx = compress_context(parts)
    assert ctx["within_budget"] is True
    assert ctx["total_chars"] <= CTX_BUDGET_TOTAL
    assert set(ctx["texts"]) == {"retrieval", "tool", "history"}


# --------------------------------------------------------------------------- #
# 缓存读写
# --------------------------------------------------------------------------- #
def test_cache_roundtrip():
    info = write_cache("hello world", tool="t")
    assert info["bytes"] == len("hello world")
    assert read_cache(info["cache_id"]) == "hello world"


def test_read_cache_offset_limit():
    info = write_cache("hello world")
    cid = info["cache_id"]
    assert read_cache(cid, offset=2, limit=3) == "llo"
    assert read_cache(cid, offset=6, limit=None) == "world"


def test_read_cache_missing():
    assert read_cache("nonexistent_id") == ""
    assert read_cache("") == ""


# --------------------------------------------------------------------------- #
# second_pass_compress
# --------------------------------------------------------------------------- #
def test_second_pass_compress_long():
    out = second_pass_compress("电表误差计算说明。" * 200)
    assert len(out) <= SUBAGENT_RETURN_LIMIT


def test_second_pass_compress_short():
    assert second_pass_compress("短") == "短"


# --------------------------------------------------------------------------- #
# 边界
# --------------------------------------------------------------------------- #
def test_edges_empty_none():
    assert strip_noise("") == ""
    assert strip_noise(None) == ""
    res = compress_tool_output("")
    assert res.level is CompressionLevel.L0_RAW
    assert res.original_chars == 0
    assert res.ratio == 0.0
    res_none = compress_tool_output(None)
    assert res_none.level is CompressionLevel.L0_RAW
    assert res_none.text == ""


def test_edges_pure_table_and_no_paragraph():
    s = structure_text("| a | b |\n| --- | --- |\n| 1 | 2 |")
    assert len(s["tables"]) == 1
    assert s["paragraphs"] == []
    s2 = structure_text("   ")
    assert s2["paragraphs"] == []
    assert s2["stats"]["chars"] == 3
