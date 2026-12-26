"""测试 meter_kb.interview_kit：规则化 Code Review / Agent 模式选择 / MCP 清单 / 数据规模。

覆盖：
  · code_review.review_diff：裸 except / 硬编码密钥 / SQL 拼接 / TODO 各命中一条；
  · code_review.review_repo：对 tmp_path 下构造的 2 个文件统计与评分；
  · agent_mode_guide.choose_mode：单工具→react、多角色→state_machine、批量模板→workflow；
  · mcp_inventory.list_mcp_servers：静态解析真实 mcp_server.py，返回非空；
  · data_scale.corpus_stats：对 tmp_path 构造的 md 文件统计字符数正确。

所有文件读写均通过 tmp_path 隔离，不触碰真实 data/ 目录。
"""

from __future__ import annotations

import pytest

interview_kit = pytest.importorskip("meter_kb.interview_kit")
from meter_kb.interview_kit.agent_mode_guide import choose_mode
from meter_kb.interview_kit.code_review import review_diff, review_repo
from meter_kb.interview_kit.data_scale import corpus_stats
from meter_kb.interview_kit.mcp_inventory import list_mcp_servers


# --------------------------------------------------------------------------- #
# code_review.review_diff
# --------------------------------------------------------------------------- #
_DIFF = """diff --git a/x.py b/x.py
--- a/x.py
+++ b/x.py
@@ -1,1 +1,9 @@
+try:
+    pass
+except:
+    pass
+api_key = "sk-1234567890abcdef"
+sql = f"select * from t where id = {uid}"
+# TODO: fix me
+def foo():
+    return 1
"""


def test_review_diff_detects_bare_except():
    issues = review_diff(_DIFF)
    assert any("裸 except" in i["issue"] for i in issues)


def test_review_diff_detects_hardcoded_secret():
    issues = review_diff(_DIFF)
    assert any("硬编码密钥" in i["issue"] for i in issues)


def test_review_diff_detects_sql_concat():
    issues = review_diff(_DIFF)
    assert any("SQL" in i["issue"] for i in issues)


def test_review_diff_detects_todo():
    issues = review_diff(_DIFF)
    assert any("TODO" in i["issue"] for i in issues)


def test_review_diff_empty_input():
    assert review_diff("") == []


def test_review_repo_stats_and_score(tmp_path):
    (tmp_path / "clean.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    (tmp_path / "dirty.py").write_text(
        "def bad():\n"
        "    try:\n"
        "        pass\n"
        "    except:\n"
        "        pass\n"
        "    api_key = 'sk-abcdefgh1234'\n",
        encoding="utf-8",
    )
    result = review_repo(tmp_path)
    assert result["total_files"] == 2
    assert result["issues"]
    assert 0 <= result["score"] < 100
    assert "扫描文件：2" in result["report_md"]


# --------------------------------------------------------------------------- #
# agent_mode_guide.choose_mode
# --------------------------------------------------------------------------- #
def test_choose_mode_single_tool_react():
    assert choose_mode("帮我查一下电表误差")["mode"] == "react"


def test_choose_mode_multi_role_state_machine():
    assert choose_mode("多角色协作评审，需要返工")["mode"] == "state_machine"


def test_choose_mode_batch_template_workflow():
    assert choose_mode("按模板批量生成 PPT")["mode"] == "workflow"


# --------------------------------------------------------------------------- #
# mcp_inventory.list_mcp_servers
# --------------------------------------------------------------------------- #
def test_list_mcp_servers_non_empty():
    servers = list_mcp_servers()
    assert len(servers) >= 1
    server = servers[0]
    assert "tools" in server
    names = {t["name"] for t in server["tools"]}
    assert "check_protocol_frame" in names


# --------------------------------------------------------------------------- #
# data_scale.corpus_stats
# --------------------------------------------------------------------------- #
def test_corpus_stats_counts_chars(tmp_path):
    c1 = "你好世界"  # 4 字符
    c2 = "abcde"  # 5 字符
    (tmp_path / "a.md").write_text(c1, encoding="utf-8")
    (tmp_path / "b.md").write_text(c2, encoding="utf-8")
    stats = corpus_stats(tmp_path)
    assert stats["files"] == 2
    assert stats["total_chars"] == len(c1) + len(c2)
    assert stats["by_ext"][".md"]["files"] == 2
    assert stats["total_bytes"] == len(c1.encode("utf-8")) + len(c2.encode("utf-8"))


def test_corpus_stats_missing_dir(tmp_path):
    stats = corpus_stats(tmp_path / "not-exist")
    assert stats["exists"] is False
    assert stats["files"] == 0
    assert stats["total_chars"] == 0
