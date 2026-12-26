"""规则化 Code Review：diff 级与仓库级静态检查（纯标准库，可离线演示）。

回应面经第 18 题「实际工作中怎么做 code review」：
把团队 CR 里高频、可机械化的人工检查项沉淀成规则，先由工具扫一遍，
人只复核工具标出的 high/medium 项，剩下的看设计、边界与测试。

规则清单（与团队 CR checklist 一一对应）：
  1. 裸 except（会吞掉 KeyboardInterrupt / SystemExit）
  2. print 调试残留
  3. 硬编码密钥 / 口令 / token
  4. SQL 字符串拼接（注入风险）
  5. 函数缺少返回类型注解
  6. 重复代码块
  7. 过深嵌套（可读性 / 圈复杂度）
  8. TODO / FIXME / XXX 遗留

设计取舍：
  · 只做「规则可判定」的检查，不试图替代人；每条 issue 都带 suggestion，方便直接贴到 MR 评论。
  · 不 import 被检查代码，全部基于文本 + ast 静态解析，安全且快。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterable

# --------------------------------------------------------------------------- #
# 规则常量
# --------------------------------------------------------------------------- #
LEVEL_WEIGHT = {"high": 8.0, "medium": 4.0, "low": 1.5}

# 硬编码密钥：赋值形态 + 常见厂商前缀
_SECRET_PATTERNS = (
    re.compile(
        r"(?i)\b(api[_-]?key|secret|password|passwd|pwd|access[_-]?token|token)\b"
        r"\s*[=:]\s*[\"'][^\"']{6,}[\"']"
    ),
    re.compile(r"\b(?:sk|pk)-[A-Za-z0-9]{8,}"),
)
_SQL_VERB_RE = re.compile(r"(?i)\b(select|insert\s+into|update\s+\w+\s+set|delete\s+from)\b")
_TODO_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+\w+\s*\(")
_PRINT_RE = re.compile(r"^\s*print\s*\(")
_BARE_EXCEPT_RE = re.compile(r"^\s*except\s*:")

_SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", "build", "dist", ".mypy_cache", ".pytest_cache", ".ruff_cache"}


def _issue(file: str, line: int, level: str, issue: str, suggestion: str) -> dict:
    return {
        "file": file,
        "line": int(line),
        "level": level,
        "issue": issue,
        "suggestion": suggestion,
    }


def _leading_spaces(text: str) -> int:
    """把 tab 按 4 空格折算后的缩进宽度。"""
    width = 0
    for ch in text:
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4
        else:
            break
    return width


def _line_rules(
    file: str, lineno: int, code: str, allow_print: bool = True, check_annotations: bool = True
) -> list[dict]:
    """对单行新增代码跑规则（不含「重复代码块 / 过深嵌套」，二者需要全局信息）。"""
    found: list[dict] = []
    stripped = code.strip()
    if not stripped:
        return found

    if _BARE_EXCEPT_RE.match(code):
        found.append(
            _issue(
                file,
                lineno,
                "high",
                "裸 except 会吞掉所有异常（含 KeyboardInterrupt/SystemExit），故障不可观测",
                "改为 except 具体异常类型；确需兜底时至少 except Exception 并记录日志",
            )
        )
    if allow_print and _PRINT_RE.match(code):
        found.append(
            _issue(
                file,
                lineno,
                "low",
                "疑似 print 调试残留（生产代码建议走 logging）",
                "换成 logging 或删除；确需保留时用统一的 logger",
            )
        )
    for pat in _SECRET_PATTERNS:
        if pat.search(code):
            found.append(
                _issue(
                    file,
                    lineno,
                    "high",
                    "疑似硬编码密钥 / 口令 / token",
                    "改为环境变量或密钥管理服务读取，并轮换已泄露的凭据",
                )
            )
            break
    if _SQL_VERB_RE.search(code) and (
        'f"' in code
        or "f'" in code
        or '" +' in code
        or "+ '" in code
        or "% (" in code
        or ".format(" in code
    ):
        found.append(
            _issue(
                file,
                lineno,
                "high",
                "SQL 语句疑似字符串拼接（注入风险）",
                "改用参数化查询（cursor.execute(sql, params) / ORM 绑定参数）",
            )
        )
    if check_annotations and _DEF_RE.match(code) and "->" not in code:
        found.append(
            _issue(
                file,
                lineno,
                "low",
                "函数缺少返回类型注解",
                "补充 -> 返回类型，便于静态检查与阅读",
            )
        )
    if _TODO_RE.search(code):
        found.append(
            _issue(
                file,
                lineno,
                "medium",
                "存在 TODO / FIXME / XXX 遗留",
                "确认是否必须本轮完成；否则建 issue 跟踪并注明负责人",
            )
        )
    return found


def _nesting_issues(file: str, entries: list[tuple[int, str, bool]]) -> list[dict]:
    """按真实代码块深度统计「控制流嵌套」，>=4 层才报。

    entries: [(lineno, code, is_added)]，按文件顺序；只对 is_added=True 的行出 issue。
    用缩进栈跟踪块开启（行尾为 `:`），def/class 不计入控制流层数，
    避免把函数体本身算作一层、也避免把列表/字典续行的缩进误判为嵌套。
    """
    issues: list[dict] = []
    stack: list[tuple[int, bool]] = []  # (缩进, 是否控制流块)
    for lineno, code, is_added in entries:
        stripped = code.strip()
        if lineno == 0 and not stripped:  # hunk 边界：重置嵌套栈
            stack.clear()
            continue
        if not stripped or stripped.startswith("#"):
            continue
        indent = _leading_spaces(code)
        while stack and indent <= stack[-1][0]:
            stack.pop()
        depth = sum(1 for _, is_control in stack if is_control)
        if is_added and depth >= 4:
            issues.append(
                _issue(
                    file,
                    lineno,
                    "low",
                    f"嵌套过深（控制流 {depth} 层，>=4），可读性与圈复杂度偏高",
                    "抽出提前返回的守卫语句或拆分为小函数",
                )
            )
        if stripped.endswith(":") and not stripped.startswith(("elif", "else")):
            is_control = not stripped.startswith(("def ", "class ", "async def "))
            stack.append((indent, is_control))
    return issues


# --------------------------------------------------------------------------- #
# diff 审查
# --------------------------------------------------------------------------- #
def _parse_hunks(diff_text: str) -> list[tuple[str, int, str, bool]]:
    """解析 unified diff，返回 [(file, new_line_no, code, is_added)]。

    上下文行也保留（用于计算真实嵌套深度），但 is_added=False 不出 issue。
    只解析 `+++` / `@@` / `+` / `-` / 空格 六类行。
    """
    rows: list[tuple[str, int, str, bool]] = []
    cur_file = ""
    new_ln = 0
    for raw in (diff_text or "").splitlines():
        if raw.startswith("+++ "):
            cur_file = raw[4:].strip()
            if cur_file.startswith("b/"):
                cur_file = cur_file[2:]
            continue
        if raw.startswith("--- "):
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_ln = int(m.group(1)) if m else 0
            rows.append((cur_file, 0, "", False))  # hunk 边界，重置嵌套栈
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            rows.append((cur_file, new_ln, raw[1:], True))
            new_ln += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            continue
        elif raw.startswith(" ") or raw == "":
            rows.append((cur_file, new_ln, raw[1:] if raw else "", False))
            new_ln += 1
    return rows


def _duplicate_lines(added: list[tuple[str, int, str]]) -> list[dict]:
    """重复代码块：同一「非平凡行」在新增内容里出现 >=3 次，或连续 3 行完全相同。"""
    issues: list[dict] = []
    counts: dict[str, list[tuple[str, int]]] = {}
    for file, lineno, code in added:
        key = code.strip()
        if len(key) >= 20:  # 忽略过短行，降低误报
            counts.setdefault(key, []).append((file, lineno))
    for key, positions in counts.items():
        if len(positions) >= 3:
            file, lineno = positions[0]
            issues.append(
                _issue(
                    file,
                    lineno,
                    "low",
                    f"重复代码块：同一段代码出现 {len(positions)} 次（{key[:40]}...）",
                    "抽成公共函数 / 配置，避免多处修改漏改",
                )
            )
    return issues


def review_diff(diff_text: str) -> list[dict]:
    """审查 unified diff，返回 [{file, line, level, issue, suggestion}]。

    :param diff_text: `git diff` 输出（unified 格式）
    """
    rows = _parse_hunks(diff_text)
    issues: list[dict] = []
    by_file: dict[str, list[tuple[int, str, bool]]] = {}
    for file, lineno, code, is_added in rows:
        if is_added:
            issues.extend(_line_rules(file or "<unknown>", lineno, code))
        by_file.setdefault(file or "<unknown>", []).append((lineno, code, is_added))
    for file, entries in by_file.items():
        issues.extend(_nesting_issues(file, entries))
    issues.extend(
        _duplicate_lines([(f, ln, code) for f, ln, code, added in rows if added])
    )

    # 去重 + 排序：high 在前，其次按文件与行号
    seen: set[tuple] = set()
    unique: list[dict] = []
    for it in issues:
        key = (it["file"], it["line"], it["issue"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)
    order = {"high": 0, "medium": 1, "low": 2}
    unique.sort(key=lambda x: (order.get(x["level"], 9), x["file"], x["line"]))
    return unique


# --------------------------------------------------------------------------- #
# 仓库审查
# --------------------------------------------------------------------------- #
def _iter_py_files(paths: Iterable[str | Path]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix == ".py":
            files.append(p)
        elif p.is_dir():
            for f in p.rglob("*.py"):
                if any(part in _SKIP_DIRS for part in f.parts):
                    continue
                files.append(f)
    # 去重 + 稳定排序
    return sorted({f.resolve() for f in files})


def _ast_missing_annotations(path: Path, source: str) -> list[dict]:
    """用 ast 找缺少返回注解的函数（比正则准，能跳过被注释掉的 def）。"""
    issues: list[dict] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return issues
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.returns is None:
                issues.append(
                    _issue(
                        str(path),
                        node.lineno,
                        "low",
                        f"函数 {node.name}() 缺少返回类型注解",
                        "补充 -> 返回类型；测试 / 脚本可豁免",
                    )
                )
    return issues


def review_repo(paths: Iterable[str | Path] | str | Path) -> dict:
    """审查目录 / 文件集合，返回 {total_files, issues, score, report_md}。

    :param paths: 单个路径或路径列表（目录会递归找 *.py，跳过缓存/依赖目录）
    """
    if isinstance(paths, (str, Path)):
        paths = [paths]
    files = _iter_py_files(paths)

    issues: list[dict] = []
    for path in files:
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            issues.append(_issue(str(path), 0, "low", f"文件读取失败：{exc}", "检查文件权限/编码"))
            continue
        lines = source.splitlines()
        # __main__ 演示段 / scripts 下的 CLI 脚本，print 属正常用法，不计入「调试残留」
        is_cli = "scripts" in path.parts
        guard = next(
            (i for i, code in enumerate(lines, start=1) if "__main__" in code),
            len(lines) + 1,
        )
        entries: list[tuple[int, str, bool]] = []
        for lineno, code in enumerate(lines, start=1):
            if code.lstrip().startswith("#"):
                continue
            entries.append((lineno, code, True))
            issues.extend(
                _line_rules(
                    str(path),
                    lineno,
                    code,
                    allow_print=(not is_cli) and lineno < guard,
                    check_annotations=False,  # 由 ast 统一判定，避免与 _ast_missing_annotations 重复
                )
            )
        issues.extend(_nesting_issues(str(path), entries))
        issues.extend(_ast_missing_annotations(path, source))

    # 去重（ast 与正则可能对同一函数各报一次）
    seen: set[tuple] = set()
    unique: list[dict] = []
    for it in issues:
        key = (it["file"], it["line"], it["issue"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)
    order = {"high": 0, "medium": 1, "low": 2}
    unique.sort(key=lambda x: (order.get(x["level"], 9), x["file"], x["line"]))

    penalty = sum(LEVEL_WEIGHT.get(it["level"], 1.0) for it in unique)
    score = max(0.0, round(100.0 - penalty, 1))

    counts = {"high": 0, "medium": 0, "low": 0}
    for it in unique:
        counts[it["level"]] = counts.get(it["level"], 0) + 1

    report_md = _render_repo_report(files, unique, counts, score)
    return {
        "total_files": len(files),
        "issues": unique,
        "score": score,
        "report_md": report_md,
    }


def _render_repo_report(files: list[Path], issues: list[dict], counts: dict, score: float) -> str:
    lines = [
        "## Code Review 报告（规则化）",
        "",
        f"- 扫描文件：{len(files)}",
        f"- 问题总数：{len(issues)}（high={counts.get('high', 0)} / medium={counts.get('medium', 0)} / low={counts.get('low', 0)}）",
        f"- 质量分：{score} / 100（high 扣 8 分，medium 扣 4 分，low 扣 1.5 分）",
        "",
    ]
    if not issues:
        lines.append("未发现规则命中项。")
        return "\n".join(lines)

    lines.append("| 文件 | 行 | 级别 | 问题 | 建议 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for it in issues:
        lines.append(
            f"| `{it['file']}` | {it['line']} | {it['level']} | {it['issue']} | {it['suggestion']} |"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 演示用样例 diff（scripts/interview_demo.py 直接调用）
# --------------------------------------------------------------------------- #
SAMPLE_DIFF = """diff --git a/meter_kb/demo.py b/meter_kb/demo.py
--- a/meter_kb/demo.py
+++ b/meter_kb/demo.py
@@ -1,3 +1,14 @@
 def load(user_id):
+    print("debug load", user_id)
+    api_key = "sk-1234567890abcdef"
+    sql = f"select * from users where id = {user_id}"
+    try:
+        conn.execute(sql)
+    except:
+        pass
+    # TODO: 补权限校验
+    if user_id:
+        if user_id:
+            if user_id:
+                if user_id:
+                    return user_id
     return None
"""


if __name__ == "__main__":  # pragma: no cover - 手动演示
    for item in review_diff(SAMPLE_DIFF):
        print(f"[{item['level']}] {item['file']}:{item['line']} {item['issue']} -> {item['suggestion']}")
