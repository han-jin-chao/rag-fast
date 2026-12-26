"""知识库内容审核与质量把控（纯标准库，项目B 工业品 AI 销售）。

入库前审核商品资料 / 素材文案 / 销售日志，检查项：
  · 空文件 / 过短（<100 字）
  · 乱码比例（替换符 / 私用区 / 控制字符）
  · 重复段落（相邻 200 字窗口哈希重复，MinHash 简化版）
  · 敏感信息（手机号 / 身份证 / 密钥正则）
  · 标题层级缺失（Markdown # 标题）

返回 status：pass / warn / reject（按评分阈值）。
"""

from __future__ import annotations

import hashlib
import re

# 敏感信息正则（工业品类资料常混入客户联系人手机号、合同身份证号、接口密钥）
_SENSITIVE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("身份证号", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    (
        "密钥/口令",
        re.compile(
            r"(?i)(api[_-]?key|access[_-]?key|secret|password|passwd|token)"
            r"\s*[:=]\s*['\"]?[^\s'\"]{6,}"
        ),
    ),
]

# 标题层级（Markdown # 标题）
_HEADING_RE = re.compile(r"(?m)^#{1,6}\s+\S")
# 表格 / 图片
_TABLE_RE = re.compile(r"\|.*\||<table", re.IGNORECASE)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img", re.IGNORECASE)

# 编码异常：替换符 / 私用区 / 控制字符
_GARBLED_RE = re.compile(r"[\ufffd\uE000-\uF8FF\u0000-\u0008\u000B\u000C\u000E-\u001F]")

# 重复段落检测参数
_DUP_WINDOW = 200
_DUP_STEP = 100

# 评分阈值
_REJECT_SCORE = 60
_WARN_SCORE = 85
_MIN_LENGTH = 100


def _garbled_ratio(text: str) -> float:
    if not text:
        return 0.0
    return len(_GARBLED_RE.findall(text)) / len(text)


def _duplicate_ratio(text: str) -> float:
    """相邻 200 字窗口哈希重复比例（MinHash 简化版）。"""
    if len(text) <= _DUP_WINDOW:
        return 0.0
    seen: set[str] = set()
    dup = 0
    total = 0
    for i in range(0, len(text) - _DUP_WINDOW + 1, _DUP_STEP):
        window = text[i : i + _DUP_WINDOW]
        digest = hashlib.md5(window.encode("utf-8", errors="ignore")).hexdigest()
        total += 1
        if digest in seen:
            dup += 1
        else:
            seen.add(digest)
    return dup / total if total else 0.0


def _sensitive_issues(text: str) -> list[dict]:
    issues: list[dict] = []
    for kind, regex in _SENSITIVE_PATTERNS:
        hits = regex.findall(text)
        if hits:
            issues.append(
                {
                    "level": "error",
                    "type": "sensitive",
                    "kind": kind,
                    "detail": f"检测到{kind} {len(hits)} 处（如 {hits[0]!r}）",
                }
            )
    return issues


def review_document(text: str, filename: str = "") -> dict:
    """审核单个文档。

    返回 {status, score, issues, stats}：
      · status  ∈ {"pass", "warn", "reject"}；
      · issues  [{level, type, detail}]（level ∈ error / warn / info）；
      · stats   {chars, lines, headings, garbled_ratio, duplicate_ratio, sensitive_hits}。
    """
    text = text or ""
    issues: list[dict] = []
    score = 100
    stripped = text.strip()

    # 空文件 / 过短
    if not stripped:
        issues.append({"level": "error", "type": "empty", "detail": "文件为空"})
        score = 0
    elif len(stripped) < _MIN_LENGTH:
        issues.append(
            {
                "level": "warn",
                "type": "too_short",
                "detail": f"正文仅 {len(stripped)} 字（<{_MIN_LENGTH} 字）",
            }
        )
        score -= 30

    # 乱码比例
    garbled = _garbled_ratio(text)
    if garbled > 0.1:
        issues.append(
            {"level": "error", "type": "garbled", "detail": f"乱码比例 {garbled:.1%}（>10%）"}
        )
        score -= 40
    elif garbled > 0.03:
        issues.append(
            {"level": "warn", "type": "garbled", "detail": f"乱码比例 {garbled:.1%}（>3%）"}
        )
        score -= 15

    # 重复段落
    dup = _duplicate_ratio(text)
    if dup > 0.5:
        issues.append(
            {"level": "warn", "type": "duplicate", "detail": f"重复窗口比例 {dup:.1%}（>50%）"}
        )
        score -= 20
    elif dup > 0.3:
        issues.append(
            {"level": "warn", "type": "duplicate", "detail": f"重复窗口比例 {dup:.1%}（>30%）"}
        )
        score -= 10

    # 敏感信息（每命中一类扣 50 分）
    sensitive_issues = _sensitive_issues(text)
    issues.extend(sensitive_issues)
    score -= 50 * len(sensitive_issues)

    # 标题层级缺失
    if stripped and not _HEADING_RE.search(text):
        issues.append(
            {"level": "warn", "type": "heading", "detail": "缺少 Markdown 标题层级"}
        )
        score -= 5

    # 表格 / 图片缺失提示（仅提示，不扣分）
    if stripped and not _TABLE_RE.search(text) and not _IMAGE_RE.search(text):
        issues.append(
            {
                "level": "info",
                "type": "structure",
                "detail": "未检测到表格或图片，建议补充结构化资料",
            }
        )

    score = max(0, min(100, score))
    if score < _REJECT_SCORE:
        status = "reject"
    elif score < _WARN_SCORE:
        status = "warn"
    else:
        status = "pass"

    return {
        "filename": filename,
        "status": status,
        "score": score,
        "issues": issues,
        "stats": {
            "chars": len(stripped),
            "lines": len(text.splitlines()),
            "headings": len(_HEADING_RE.findall(text)),
            "garbled_ratio": round(garbled, 4),
            "duplicate_ratio": round(dup, 4),
            "sensitive_hits": len(sensitive_issues),
        },
    }


__all__ = ["review_document"]