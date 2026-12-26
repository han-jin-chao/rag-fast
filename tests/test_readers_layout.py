"""版面解析纯逻辑单测：Word 表格序列化（不依赖 python-docx / pypdf）。

`_table_to_markdown` 只用到 `table.rows[*].cells[*].text`，这里用轻量替身
喂数据，验证它产出的 Markdown 能被 `extract_tables` 的 `_parse_md_tables` 解析。
"""

from __future__ import annotations

from meter_kb.readers.attachment import _table_to_markdown


class _Cell:
    def __init__(self, text: str) -> None:
        self.text = text


class _Row:
    def __init__(self, texts) -> None:
        self.cells = [_Cell(t) for t in texts]


class _Table:
    def __init__(self, rows) -> None:
        self.rows = [_Row(r) for r in rows]


def test_table_to_markdown_header_and_separator():
    md = _table_to_markdown(_Table([["指标", "要求"], ["终端在线率", "≥99.50%"]]))
    lines = md.splitlines()
    assert lines[0] == "| 指标 | 要求 |"
    assert lines[1] == "| --- | --- |"
    assert lines[2] == "| 终端在线率 | ≥99.50% |"


def test_table_to_markdown_pads_ragged_rows():
    md = _table_to_markdown(_Table([["a", "b"], ["c"]]))
    assert md.splitlines()[2] == "| c |  |"


def test_table_to_markdown_skips_empty_table():
    assert _table_to_markdown(_Table([])) == ""
    assert _table_to_markdown(_Table([["", " "]])) == ""


def test_table_to_markdown_collapses_whitespace():
    md = _table_to_markdown(_Table([["多行\n文本", "值"]]))
    assert md.splitlines()[0] == "| 多行 文本 | 值 |"


def test_table_to_markdown_merged_cells_keep_column_count():
    # 合并单元格在 python-docx 里会重复出现在 row.cells：内容不丢、列数对齐
    md = _table_to_markdown(_Table([["合并", "合并", "c"], ["1", "2", "3"]]))
    assert all(line.count("|") == 4 for line in md.splitlines())


def test_table_to_markdown_separator_matches_markdown_spec():
    """分隔行必须是合法 Markdown 表格分隔行（`extract_tables` 靠它认表头）。"""
    import re

    sep = re.compile(r"^:?-{1,}:?$")
    md = _table_to_markdown(_Table([["指标", "要求"], ["在线率", "≥99.5%"]]))
    cells = [c.strip() for c in md.splitlines()[1].strip("|").split("|")]
    assert cells and all(sep.match(c) for c in cells)
