"""测试 meter_kb.domain.is_meter_domain 的域内 / 域外判定。

覆盖：专业关键词命中、通用前缀优先、大小写与空白、空值与 None。
"""

import pytest

from meter_kb.domain import is_meter_domain


@pytest.mark.parametrize(
    "question",
    [
        "电表怎么校准？",
        "DL/T 645 规约是什么",
        "三相四线表接线",
        "Err-02 故障码怎么处理",
        "698 报文帧结构",
        "投标技术规范书怎么写",
        "请问电表误差如何计算",
    ],
)
def test_domain_keywords_are_in_domain(question):
    assert is_meter_domain(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "今天天气怎么样",
        "帮我写一段代码",
        "Python 怎么安装",
        "你是谁",
        "历史事件有哪些",
        "股票行情如何",
    ],
)
def test_generic_prefixes_are_out_of_domain(question):
    assert is_meter_domain(question) is False


def test_generic_prefix_wins_over_domain_keyword():
    # 通用前缀优先于专业词，避免“今天电表…”被误判为域内
    assert is_meter_domain("今天电表怎么样") is False


def test_case_insensitive_and_whitespace():
    assert is_meter_domain("  DL/T 645  ") is True
    assert is_meter_domain("dl/t 645") is True


def test_empty_none_and_blank():
    assert is_meter_domain("") is False
    assert is_meter_domain(None) is False
    assert is_meter_domain("   ") is False


def test_plain_question_without_keyword_is_out_of_domain():
    assert is_meter_domain("请介绍一下你自己") is False


@pytest.mark.parametrize(
    "question",
    [
        "DTZ1352 的额定电压是多少？",
        "DDZY608 表怎么样",
        "dtsd341 的电流规格",
        "额定电压 3×220/380V 是什么意思",
        "参比电压和额定电流怎么理解",
    ],
)
def test_model_code_and_param_keywords_are_in_domain(question):
    """型号 / 参数提问没有「电表」字样，也必须判域内（实测曾被误判域外转联网）。"""
    assert is_meter_domain(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "今天天气怎么样",
        "现在几点了",
        "帮我写一段 python 代码",
    ],
)
def test_generic_prefix_still_wins_over_model_pattern(question):
    assert is_meter_domain(question) is False


@pytest.mark.parametrize(
    "question",
    [
        "rtx4090 值得买吗",
        "gpt4 怎么用",
        "win11 怎么升级",
    ],
)
def test_non_meter_codes_are_out_of_domain(question):
    """型号规则只认 d 开头的电表型号代号，不误伤显卡 / 系统 / 大模型代号。"""
    assert is_meter_domain(question) is False