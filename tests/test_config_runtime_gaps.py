"""回归：两处「有配置但主链路未使用」的开关必须有明确默认值。

  · HITL.chat_enabled：对话页 /chat 是否允许人工确认挂起，默认关闭（无确认 UI）；
  · TERMINOLOGY.retrieve_boost：术语精确增强是否接入检索，默认开启。
"""

from __future__ import annotations


def test_hitl_chat_enabled_default_false():
    from meter_kb.config import HITL

    assert "chat_enabled" in HITL, "HITL 必须显式提供 chat_enabled，避免路由层硬编码"
    assert HITL["chat_enabled"] is False, "对话页默认无确认 UI，必须默认关闭 HITL"


def test_terminology_retrieve_boost_default_true():
    from meter_kb.config import TERMINOLOGY

    assert "retrieve_boost" in TERMINOLOGY
    assert TERMINOLOGY["retrieve_boost"] is True
