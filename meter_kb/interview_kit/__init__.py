"""面试演示工具集（interview_kit）：把面经里被问到的能力做成可运行、可验证的小工具。

设计原则：
  · 纯标准库优先，`import meter_kb.interview_kit` 不触发 langchain / llama_index / pymilvus；
  · 每个模块都可独立 `python -m meter_kb.interview_kit.xxx` 演示；
  · 与真实实现的对应关系写在各自模块 docstring 里，避免「演示归演示、项目归项目」。

模块：
  code_review      diff / 仓库级规则化 CR（回应第 18 题）
  memory_probe     短期 + 长期记忆读写实测（回应第 16 题）
  agent_mode_guide react / 状态机 / 工作流 选择指南（回应第 13、14 题）
  mcp_inventory    MCP 工具清单静态解析（回应第 12 题）
  data_scale       语料与向量规模实测（回应第 4 题）
"""

from .agent_mode_guide import choose_mode, mode_report, mode_table
from .code_review import SAMPLE_DIFF, review_diff, review_repo
from .data_scale import corpus_stats, scale_report, vector_stats
from .mcp_inventory import list_mcp_servers, mcp_report
from .memory_probe import long_term_probe, memory_report, short_term_probe

__all__ = [
    # code_review
    "review_diff",
    "review_repo",
    "SAMPLE_DIFF",
    # memory_probe
    "short_term_probe",
    "long_term_probe",
    "memory_report",
    # agent_mode_guide
    "choose_mode",
    "mode_table",
    "mode_report",
    # mcp_inventory
    "list_mcp_servers",
    "mcp_report",
    # data_scale
    "corpus_stats",
    "vector_stats",
    "scale_report",
]
