"""测试 meter_kb.readers.attachment 对 .xls / .xlsx 的处理。

背景（P0）：attachment.py 在 TEXT_EXTS 中声明支持 .xls，但 .xlsx 与 .xls 共用
openpyxl.load_workbook 解析，而 openpyxl 只支持 .xlsx。导致所有 .xls 附件必然
抛 openpyxl 的模糊异常，上层拿不到可操作提示。

修复口径：保留 .xls 在 TEXT_EXTS（不改上层路由），但在读取 .xls 的分支显式抛
ValueError，消息指引改用 .xlsx；不引入 xlrd 等新依赖；不吞异常。
"""

import pytest

from meter_kb.readers.attachment import extract_text

# OLE2 复合文档魔数：老式 .xls 的字节特征，这里只用来伪造一个「.xls」文件。
_XLS_MAGIC = b"\xd0\xcf\x11\xe0"


def test_xls_raises_value_error_with_xlsx_hint(tmp_path):
    """读取 .xls 必须抛 ValueError，且消息含 .xlsx 与「暂不支持」的明确指引。"""
    xls = tmp_path / "报表.xls"
    xls.write_bytes(_XLS_MAGIC)

    with pytest.raises(ValueError) as excinfo:
        extract_text(xls.name, xls.read_bytes())

    msg = str(excinfo.value)
    assert ".xlsx" in msg
    assert "暂不支持" in msg


def test_xls_not_silently_returned_as_empty(tmp_path):
    """.xls 不能被静默当作「无文字」的空结果返回：必须抛错而不是返回空串。"""
    xls = tmp_path / "报表.xls"
    xls.write_bytes(_XLS_MAGIC)

    with pytest.raises(ValueError):
        extract_text(xls.name, xls.read_bytes())


def test_xlsx_still_readable(tmp_path):
    """.xlsx 路径行为不变：合法 .xlsx 仍能读出单元格内容。"""
    pytest.importorskip(
        "openpyxl",
        reason="环境未安装 openpyxl，.xlsx 用例跳过（该路径未改动，本机无库可验）",
    )
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active["A1"] = "电表校准"
    xlsx = tmp_path / "正常.xlsx"
    wb.save(xlsx)

    text = extract_text(xlsx.name, xlsx.read_bytes())
    assert "电表校准" in text
