"""Agent 微调落地流水线（数据工程 + 评测器 + 纯 numpy 轻量分类头）。

模块划分：
    schema      工具规格（名称 / 描述 / 参数）加载与参数校验
    collect     数据来源采集：人工标注 golden、线上 MCP 审计、trace 库
    build_sft   确定性模板增强 + ShareGPT / DPO 数据构造
    quality     去重、统计、分层划分、逐条质检
    export      llama-factory 格式导出（sft / dpo / 评测集）
    evaluate    工具选择准确率、参数 F1、完全匹配率、混淆矩阵
    light_tune  纯 numpy 的 TF-IDF + softmax 回归（验证数据有效性）

本包不依赖 torch / transformers / sklearn，LLM 的 LoRA 训练只产出配置与启动脚本。
"""

__all__ = [
    "schema",
    "collect",
    "build_sft",
    "quality",
    "export",
    "evaluate",
    "light_tune",
]
