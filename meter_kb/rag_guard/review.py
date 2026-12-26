"""知识库内容审核与质量把控（纯标准库）。

检查项：
  · 空文件 / 过短（<100 字）
  · 乱码比例（替换符 / 私用区 / 控制字符）
  · 重复段落（MinHash 简化版：相邻 200 字窗口哈希重复）
  · 敏感信息（手机号 / 身份证 / 密钥正则）
  · 编码异常
  · 标题层级缺失
  · 表格 / 图片缺失提示

verdict：pass / warn / reject（按评分阈值）。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

# 可直接按文本审核的格式；docx/pdf/xlsx/pptx 需先解析（pypdf / python-docx /
# openpyxl），本模块保持纯标准库、不引入这些依赖，按文本硬读只会得到乱码。
TEXT_REVIEW_EXTS = {".md", ".txt", ".csv"}

# 敏感信息正则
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
    for kind, rx in _SENSITIVE_PATTERNS:
        hits = rx.findall(text)
        if hits:
            issues.append(
                {
                    "level": "error",
                    "type": "sensitive",
                    "detail": f"检测到{kind} {len(hits)} 处（如 {hits[0]!r}）",
                }
            )
    return issues


def review_document(file_name: str, text: str) -> dict:
    """审核单个文档，返回 {file_name, score, issues, verdict}。"""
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

    # 敏感信息
    issues.extend(_sensitive_issues(text))
    score -= 50 * sum(1 for i in issues if i["type"] == "sensitive")

    # 标题层级缺失
    if stripped and not _HEADING_RE.search(text):
        issues.append(
            {"level": "warn", "type": "heading", "detail": "缺少 Markdown 标题层级"}
        )
        score -= 5

    # 表格 / 图片缺失提示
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
        verdict = "reject"
    elif score < _WARN_SCORE:
        verdict = "warn"
    else:
        verdict = "pass"

    return {
        "file_name": file_name,
        "score": score,
        "issues": issues,
        "verdict": verdict,
    }


def _decode_text(data: bytes) -> str:
    """字节 → 文本：优先 UTF-8，失败退 GBK，再退 latin-1。"""
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _looks_binary(data: bytes) -> bool:
    """含 NUL 字节即视为二进制（任何文本编码都不会出现 0x00）。

    docx/xlsx/pptx 本质是 zip，同样含 NUL，靠这条也能挡住「当文本读成乱码」。
    """
    return b"\x00" in data


def review_corpus(docs_dir, text_exts=None) -> dict:
    """审核整个知识库目录，返回 {total, passed, warned, rejected, items, skipped}。

    默认只审「可直接按文本读取」的格式（``TEXT_REVIEW_EXTS``）。docx/pdf/xlsx/pptx
    需要先解析（pypdf / python-docx / openpyxl），本模块刻意保持纯标准库、不引入
    这些依赖；把它们按文本硬读只会得到乱码，会被误判成「乱码 / 低质」，污染结论。
    被跳过的文件记进 ``skipped``，报告里可见，不静默。
    """
    root = Path(docs_dir)
    exts = {ext.lower() for ext in (text_exts or TEXT_REVIEW_EXTS)}
    items: list[dict] = []
    skipped: list[str] = []
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if path.suffix.lower() not in exts:
                skipped.append(rel)
                continue
            try:
                data = path.read_bytes()
            except OSError:
                skipped.append(rel)
                continue
            if _looks_binary(data):
                skipped.append(rel)
                continue
            items.append(review_document(rel, _decode_text(data)))

    passed = sum(1 for i in items if i["verdict"] == "pass")
    warned = sum(1 for i in items if i["verdict"] == "warn")
    rejected = sum(1 for i in items if i["verdict"] == "reject")
    return {
        "total": len(items),
        "passed": passed,
        "warned": warned,
        "rejected": rejected,
        "items": items,
        "skipped": skipped,
    }


def build_quality_report(docs_dir) -> str:
    """生成知识库质量审核报告（Markdown）。"""
    summary = review_corpus(docs_dir)
    lines = [
        "# 知识库内容质量审核报告",
        "",
        f"- 文件总数：{summary['total']}",
        f"- 通过（pass）：{summary['passed']}",
        f"- 告警（warn）：{summary['warned']}",
        f"- 拒绝（reject）：{summary['rejected']}",
        f"- 跳过（非受支持类型）：{len(summary['skipped'])}",
        "",
        "## 明细",
        "",
        "| 文件 | 评分 | 结论 | 问题 |",
        "| --- | --- | --- | --- |",
    ]
    for item in summary["items"]:
        if item["issues"]:
            detail = "；".join(
                f"[{i['level']}] {i['detail']}" for i in item["issues"]
            )
        else:
            detail = "—"
        lines.append(
            f"| {item['file_name']} | {item['score']} | {item['verdict']} | {detail} |"
        )
    if summary["skipped"]:
        lines.extend(["", "## 已跳过（非受支持类型）", ""])
        lines.extend(f"- {name}" for name in summary["skipped"])
    return "\n".join(lines)
