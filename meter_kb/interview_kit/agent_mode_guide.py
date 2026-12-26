"""Agent 模式选择指南：按任务特征给出 react / state_machine / workflow 的选择与理由。

回应面经第 13、14 题「不同功能之间 Agent 模式怎么选」「为什么 PPT 生成用状态机（工作流）」。

三种模式的本质区别（答题主线）：
  · react          —— 路径由模型动态决定，单轮/少轮工具调用即可收敛（最轻，默认）
  · state_machine  —— 多个角色/多轮迭代，需要显式状态、条件边与终止条件（LangGraph）
  · workflow       —— 步骤固定、输入输出确定的产物生成，用确定性 DAG 编排（PPT / 报告 / 批处理）

判断顺序：先看「步骤是否固定」→ 再看「是否需要多角色/多轮返工」→ 都不满足则 ReAct。
"""

from __future__ import annotations

# 关键词信号：命中越多，越倾向该模式
_SIGNALS = {
    "workflow": (
        "ppt", "幻灯片", "slides", "报告生成", "生成报告", "流水线", "批处理", "批量",
        "模板", "定时任务", "固定步骤", "数据管道", "etl", "排版", "导出",
    ),
    "state_machine": (
        "多角色", "协作", "评审", "返工", "撰写", "调研", "多步", "supervisor",
        "辩论", "交叉验证", "长期任务", "状态机", "编排", "agent 团队",
    ),
    "react": (
        "查询", "校验", "解析", "计算", "组帧", "查一下", "简单", "单个", "翻译",
        "总结", "问答", "搜索", "检索", "报错", "诊断",
    ),
}

_REASON = {
    "workflow": "步骤固定、输入输出确定，用确定性 DAG/工作流编排最稳，结果可复现、可回放",
    "state_machine": "需要多角色协作或多轮「评审-返工」迭代，必须用显式状态 + 条件边 + 终止条件，否则容易失控",
    "react": "单次/少次工具调用即可收敛，路径由模型动态决定，ReAct 最轻、延迟最低",
}

_ORCHESTRATION = {
    "react": "LLM 循环：Thought → Action(工具) → Observation，直到给出最终答案；LangChain create_agent / Deep Agents",
    "state_machine": "LangGraph StateGraph：supervisor 调度 → 业务节点 → review → 条件边回炉/定稿；带最大迭代数",
    "workflow": "固定 DAG：节点是确定性函数或子 Agent，按预先定义顺序执行，节点间传结构化产物",
}


def choose_mode(task: str) -> dict:
    """根据任务描述选择 Agent 模式，返回 {mode, reason, orchestration, signals}。

    :param task: 任务的自然语言描述
    """
    text = (task or "").lower()
    scores = {mode: sum(1 for kw in kws if kw in text) for mode, kws in _SIGNALS.items()}
    hits = {mode: [kw for kw in _SIGNALS[mode] if kw in text] for mode in _SIGNALS}

    # 显式指定优先
    if "工作流" in text or "workflow" in text:
        mode = "workflow"
    elif "状态机" in text or "state machine" in text:
        mode = "state_machine"
    elif "react" in text:
        mode = "react"
    else:
        best = max(scores.values())
        if best == 0:
            mode = "react"
        else:
            # 并列时按 workflow > state_machine > react 的确定性优先（越固定越优先）
            for candidate in ("workflow", "state_machine", "react"):
                if scores[candidate] == best:
                    mode = candidate
                    break

    reason = _REASON[mode]
    if scores[mode] == 0:
        reason += "（未命中任何显式特征，按默认单次工具调用处理）"

    return {
        "mode": mode,
        "reason": reason,
        "orchestration": _ORCHESTRATION[mode],
        "signals": {"scores": scores, "hits": {k: v for k, v in hits.items() if v}},
    }


def mode_table() -> list[dict]:
    """返回三种模式的对照表（面试可直接照着讲）。"""
    return [
        {
            "mode": "react",
            "名称": "ReAct 单 Agent",
            "适用": "单轮/少轮工具调用，路径由模型动态决定：查询、校验、解析、计算、单文档问答",
            "不适用": "多角色协作、严格步骤、长链路产物生成",
            "编排": _ORCHESTRATION["react"],
            "项目实现": "meter_kb/agent.py build_agent()：create_agent / create_deep_agent + 工具集 + checkpointer",
        },
        {
            "mode": "state_machine",
            "名称": "多 Agent 状态机",
            "适用": "多角色协作、需要「评审-返工」闭环与终止条件的复杂任务",
            "不适用": "简单查询（过度编排只会增加延迟与 token）",
            "编排": _ORCHESTRATION["state_machine"],
            "项目实现": "meter_kb/multiagent/core.py build_graph()：supervisor→research→write→review→revise→finalize，迭代>=3 强制 finalize",
        },
        {
            "mode": "workflow",
            "名称": "确定性工作流",
            "适用": "步骤固定、输入输出确定的产物生成：PPT、报告、批量处理、ETL",
            "不适用": "需求不确定、探索性任务（DAG 写死会僵化）",
            "编排": _ORCHESTRATION["workflow"],
            "项目实现": "本项目未单独实现 workflow 引擎；PPT 生成属典型 workflow（大纲→页面规划→逐页生成→排版校验）",
        },
    ]


def mode_report() -> str:
    """输出 Markdown 模式对照表 + 几个示例选择结果。"""
    examples = [
        "帮我查一下 DL/T 645 报文的校验和怎么算",
        "调研智能电表通信规约，写一份对比报告并评审",
        "按模板批量生成 30 页投标技术方案 PPT",
    ]
    lines = [
        "## Agent 模式选择",
        "",
        "| 模式 | 适用 | 不适用 | 编排 | 项目实现 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in mode_table():
        lines.append(
            f"| {row['mode']}（{row['名称']}） | {row['适用']} | {row['不适用']} | {row['编排']} | {row['项目实现']} |"
        )
    lines += ["", "### 示例判定", ""]
    for task in examples:
        r = choose_mode(task)
        lines.append(f"- 「{task}」→ **{r['mode']}**：{r['reason']}")
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - 手动演示
    print(mode_report())
