"""一条命令跑完所有面试演示探针，输出 Markdown 报告。

用法：
    python scripts/interview_demo.py

设计：每个探针独立 try/except，单项失败只标注原因、不中断后续；
不依赖 Milvus / LLM / 网络，纯标准库环境也能跑完（缺依赖的项会明确说明）。
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from meter_kb.interview_kit import (  # noqa: E402
    SAMPLE_DIFF,
    list_mcp_servers,
    mcp_report,
    memory_report,
    mode_report,
    review_diff,
    review_repo,
    scale_report,
)


def _section(title: str, body: str) -> None:
    text = body.strip()
    # 报告函数自带 `## 标题`，去掉首行避免与 section 标题重复
    if text.startswith("## "):
        text = text.split("\n", 1)[1].strip()
    print(f"\n## {title}\n")
    print(text)


def _code_review_report() -> str:
    """diff 级演示 + 仓库级扫描（扫描临时 fixture，避免扫描工具自身规则字符串造成自指误报）。"""
    diff_issues = review_diff(SAMPLE_DIFF)
    lines = ["### 1) 规则化 diff 审查（示例 diff）", ""]
    if diff_issues:
        lines.append("| 文件 | 行 | 级别 | 问题 | 建议 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for it in diff_issues:
            lines.append(
                f"| `{it['file']}` | {it['line']} | {it['level']} | {it['issue']} | {it['suggestion']} |"
            )
    else:
        lines.append("未发现规则命中项。")

    # 2) 仓库级扫描：构造一个「有问题的样本文件 + 一个干净文件」作为 fixture
    import tempfile

    bad = '''import sqlite3\n\ndef get_user(conn, uid):\n    print("debug", uid)\n    api_key = "sk-abcdef1234567890"\n    sql = f"select * from users where id = {uid}"\n    try:\n        conn.execute(sql)\n    except:\n        pass\n    # TODO: 补权限校验\n    if uid:\n        if uid:\n            if uid:\n                if uid:\n                    return uid\n'''
    good = '''def add(a: int, b: int) -> int:\n    return a + b\n'''
    with tempfile.TemporaryDirectory(prefix="meter_cr_fixture_") as tmp:
        Path(tmp, "bad.py").write_text(bad, encoding="utf-8")
        Path(tmp, "good.py").write_text(good, encoding="utf-8")
        repo = review_repo([tmp])

    lines += ["", "### 2) 仓库级扫描（临时 fixture：bad.py + good.py）", ""]
    lines.append(
        f"- 扫描文件：{repo['total_files']}；问题：{len(repo['issues'])}；质量分：{repo['score']}/100"
    )
    if repo["issues"]:
        lines += ["", repo["report_md"].split("\n", 5)[-1]]
    return "\n".join(lines)


def _mcp_report_safe() -> str:
    servers = list_mcp_servers()
    tools = sum(len(s.get("tools") or []) for s in servers)
    if tools == 0:
        detail = servers[0].get("error", "未解析到工具") if servers else "无 Server 信息"
        raise RuntimeError(f"MCP 工具解析为空：{detail}")
    return mcp_report()


def main() -> int:
    print("# 电表知识库 RAG 平台 · 面试演示报告")
    print(f"\n> 生成时间：运行本机；仓库根：`{_REPO_ROOT}`")

    sections = [
        ("数据规模实测（第 4 题）", scale_report),
        ("MCP 工具清单（第 12 题）", _mcp_report_safe),
        ("记忆机制实测（第 16 题）", memory_report),
        ("Agent 模式选择（第 13、14 题）", mode_report),
        ("Code Review 演示（第 18 题）", _code_review_report),
    ]

    failures: list[str] = []
    for title, fn in sections:
        try:
            body = fn()
            _section(title, body)
        except Exception as exc:  # noqa: BLE001 - 单项失败不中断整体
            failures.append(f"{title}: {type(exc).__name__}: {exc}")
            print(f"\n## {title}\n")
            print(f"> [失败] {type(exc).__name__}: {exc}")
            if "--verbose" in sys.argv:
                traceback.print_exc()

    print("\n---\n")
    if failures:
        print(f"完成（{len(sections) - len(failures)}/{len(sections)} 项成功）。失败项：")
        for f in failures:
            print(f"- {f}")
    else:
        print(f"完成：{len(sections)}/{len(sections)} 项全部成功。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
