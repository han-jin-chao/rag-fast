"""Triage 分流判据回归：多跳意图升级、单跳查表不升级、长度兜底。

背景：`/chat` 原来只会走单 Agent，多 Agent 工作流只挂在 `/agents` 上。
为了让聊天入口能用到编排，加了 `meter_kb.triage.should_escalate` 做确定性分流。
判据必须窄——升级要多花 3~4 次模型调用，误升级会把简单问答拖进多轮编排。
"""

from __future__ import annotations

import pytest

from meter_kb.triage import ESCALATE_MIN_LEN, should_escalate


@pytest.mark.parametrize(
    "question",
    [
        "排查一下这只表为什么计量偏快",
        "帮我诊断一下通信失败",
        "定位这个终端离线的原因",
        "跨文档对比新旧检定规程的差异",
        "DL/T 645 和 DL/T 698 的区别是什么",
        "0.5S 级和 1.0 级电表哪个更合适",
        "这两份资料的差异在哪里",
    ],
)
def test_should_escalate_on_multi_hop_intent(question: str) -> None:
    """命中排查 / 诊断 / 跨文档对比 / 选型 等显式多跳意图时应升级。"""
    escalated, reason = should_escalate(question)
    assert escalated is True
    assert reason.startswith("命中多跳信号")


@pytest.mark.parametrize(
    "question",
    [
        "DTZ1352 的基本误差限是多少",
        "Err-08 什么原因",
        "0.5S 级电表在 Imax 下的误差限",
        "接线图怎么看",
        "电能表铭牌上的 Imax 是什么意思",
        "帮我选个表",
    ],
)
def test_should_not_escalate_on_single_hop_lookup(question: str) -> None:
    """单跳查表（型号 / 错误码 / 参数 / 接线）不应升级。"""
    assert should_escalate(question)[0] is False


def test_short_question_never_escalates() -> None:
    """短问题几乎都是查表，长度兜底优先于关键词。"""
    # 「选型」本身是多跳关键词，但长度不足时不升级
    assert len("选型") < ESCALATE_MIN_LEN
    assert should_escalate("选型")[0] is False


def test_empty_question_does_not_raise() -> None:
    """空 / 纯空白输入按不升级处理，不抛异常。"""
    assert should_escalate("")[0] is False
    assert should_escalate("   ")[0] is False


def test_reason_lists_at_most_three_keywords() -> None:
    """原因文案最多列 3 个命中关键词，避免前端展示过长。"""
    _, reason = should_escalate("跨文档对比三份规程的差异并排查根因")
    assert reason.count("、") <= 2
