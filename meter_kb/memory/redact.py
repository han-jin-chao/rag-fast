"""对话记忆脱敏（纯标准库，无外部依赖）。

用途：归档落盘前、送摘要模型前，对手机号 / 身份证 / 密钥赋值做掩码。
风格统一为「保留首尾、中间打码」，保留「这是个手机号」的可读形态，
不做整段 `[REDACTED]` 替换（会丢失上下文，摘要里也没法判断用户给过什么）。

开关：MEMORY_ENHANCE["redact_enabled"]（配置中心可热更新，默认 true）。
失败策略：redact_text 绝不上抛异常——任何内部异常都返回原文，避免脱敏拖垮问答主流程。
"""

from __future__ import annotations

import logging
import re

from ..config import MEMORY_ENHANCE

logger = logging.getLogger(__name__)

# 手机号：11 位，1 开头（1[3-9]）
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
# 身份证：18 位 = 6 位地址码 + 8 位生日 + 4 位顺序码/校验码
_ID_CARD_RE = re.compile(r"(?<!\d)(\d{6})\d{8}([\dXx]{4})(?!\d)")
# 密钥赋值：api_key=xxx / access-key: xxx / secret=xxx / password: xxx / token=xxx
_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?key|secret[_-]?key|secret|password|passwd|token)\b"
    r"(\s*[:=]\s*)(['\"]?)([^\s'\",;]{6,})"
)


def _mask_middle(
    value: str, keep_head: int, keep_tail: int, max_stars: int = 4, min_stars: int = 4
) -> str:
    """保留首尾、中间打码；可隐藏位数不足 min_stars 时整段打码（宁可多遮，不漏明文）。"""
    hidden = len(value) - keep_head - keep_tail
    if hidden < min_stars:
        return "****"
    return value[:keep_head] + "*" * min(hidden, max_stars) + value[-keep_tail:]


def _redact(text: str) -> str:
    # 顺序有讲究：先密钥（值可能本身就是手机号），再手机号，最后身份证；
    # 打码后插入的 '*' 会让后续正则不再命中同一段，避免二次打码。
    text = _SECRET_RE.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}"
        f"{_mask_middle(m.group(4), keep_head=3, keep_tail=4)}",
        text,
    )
    text = _PHONE_RE.sub(lambda m: _mask_middle(m.group(0), 3, 4), text)
    text = _ID_CARD_RE.sub(
        lambda m: _mask_middle(m.group(0), 6, 4, max_stars=8), text
    )
    return text


def redact_text(text: str) -> str:
    """对手机号 / 身份证 / 密钥赋值做掩码；任何异常都返回原文（绝不上抛）。"""
    if not text:
        return text
    try:
        return _redact(text)
    except Exception:  # noqa: BLE001 脱敏是增值能力，失败必须退回原文而不是打断主流程
        logger.warning("记忆脱敏失败，已退回原文（不影响问答）", exc_info=True)
        return text


def redact_enabled() -> bool:
    """脱敏开关；读不到配置时按关闭处理（保持旧行为）。"""
    try:
        return bool(MEMORY_ENHANCE.get("redact_enabled", False))
    except Exception:  # noqa: BLE001
        return False
