"""补测：此前无独立测试文件的领域规则模块（calc / protocol / bid_review）。

这些模块是「规则计算 + 报文编解码」，属于确定性逻辑，必须有用例锁住行为，
否则重构时容易出现「工具能调但算错」的静默故障。
"""

from __future__ import annotations


# ============================ calc：相对误差与准确度等级 ============================


def test_calc_meter_error_within_limit():
    from meter_kb.calc import calc_meter_error

    out = calc_meter_error(100.0, 100.2, "1.0")
    assert "相对误差" in out
    assert "0.200%" in out
    assert "合格" in out


def test_calc_meter_error_over_limit():
    from meter_kb.calc import calc_meter_error

    out = calc_meter_error(100.0, 105.0, "1.0")
    assert "超差" in out or "不合格" in out


def test_calc_meter_error_zero_standard():
    from meter_kb.calc import calc_meter_error

    out = calc_meter_error(0, 100.0, "1.0")
    assert "不能为 0" in out


def test_calc_meter_error_non_numeric():
    from meter_kb.calc import calc_meter_error

    assert "必须是数字" in calc_meter_error("abc", 100.0, "1.0")


def test_calc_meter_error_unknown_accuracy_class():
    from meter_kb.calc import calc_meter_error

    # 未知等级不应抛异常
    out = calc_meter_error(100.0, 100.1, "X9")
    assert isinstance(out, str) and out


# ============================ protocol：报文编解码 ============================


def test_build_then_parse_645_roundtrip():
    from meter_kb.protocol import build_645_frame, parse_645

    frame = build_645_frame("012345678901", control="11", data_hex="04000100")
    assert isinstance(frame, str) and frame
    parsed = parse_645(frame)
    assert parsed["ok"] is True
    assert parsed["protocol"].startswith("DL/T 645")


def test_parse_645_invalid_hex():
    from meter_kb.protocol import parse_645

    parsed = parse_645("ZZZZ")
    assert parsed["ok"] is False


def test_parse_645_empty():
    from meter_kb.protocol import parse_645

    assert parse_645("")["ok"] is False


def test_check_frame_returns_text():
    from meter_kb.protocol import build_645_frame, check_frame

    frame = build_645_frame("012345678901", control="11", data_hex="04000100")
    assert isinstance(check_frame(frame), str)


def test_parse_frame_dispatch_698_and_645():
    from meter_kb.protocol import build_645_frame, parse_frame

    frame = build_645_frame("012345678901", control="11", data_hex="04000100")
    assert isinstance(parse_frame(frame, "DL/T 645"), str)
    # 未知协议应降级为 645 分支而不是抛异常
    assert isinstance(parse_frame(frame, "未知协议"), str)


def test_build_frame_invalid_input():
    from meter_kb.protocol import build_frame

    # 非法参数不应抛异常，应返回可读文本
    out = build_frame(address="", control="", data_hex="xyz", protocol="DL/T 645")
    assert isinstance(out, str)


# ============================ bid_review：投标审核意图判定 ============================


def test_bid_review_with_document():
    from meter_kb.bid_review import is_bid_review_request

    assert is_bid_review_request("请审核这份技术规范书", has_document=True) is True


def test_bid_review_attachment_name_match():
    from meter_kb.bid_review import is_bid_review_request

    # 附件名命中 + 明确指向「附件」的审核口吻 → 进入审核流程
    assert (
        is_bid_review_request(
            "帮我审一下附件", attachment_names=["某项目投标技术规范书.docx"], has_document=False
        )
        is True
    )


def test_bid_review_attachment_but_vague_wording():
    from meter_kb.bid_review import is_bid_review_request

    # 只说「帮我审一下」、既没附件正文也没明确指向 → 不进入审核，避免误判
    assert (
        is_bid_review_request(
            "帮我审一下", attachment_names=["某项目投标技术规范书.docx"], has_document=False
        )
        is False
    )


def test_bid_review_knowledge_question_not_review():
    from meter_kb.bid_review import is_bid_review_request

    # 知识问答（无文档）不应误判为审核任务
    assert is_bid_review_request("投标文件审核要点有哪些") is False


def test_bid_review_empty_input():
    from meter_kb.bid_review import is_bid_review_request

    assert is_bid_review_request("") is False
    assert is_bid_review_request("", attachment_names=None, has_document=False) is False
