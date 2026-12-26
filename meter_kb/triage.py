"""Triage：判断一个问题是否值得升级到多 Agent 工作流。

定位：Chat 入口的分流判据，与 `domain.py` 同层——只做判定，不持有状态、不调用模型。
`/chat` 默认走单 Agent（ReAct / Deep Agents），多 Agent 工作流要多花 3~4 次模型调用
（LangChain 实测：单任务 Router 3 次 / Subagents 4 次），所以判据必须窄：
宁可漏升级，也不要把简单问答拖进多轮编排。

只认用户显式表达的多跳意图（排查 / 诊断 / 跨文档对比 / 选型）；
「DTZ1352 参数」「Err-08 什么原因」这类单跳查表不含任何关键词，自然不会被升级。

纯标准库实现，离线可跑、结果可复现，便于进单测。
"""

from __future__ import annotations

# 多跳信号：命中即升级。顺序不重要，仅用于生成原因文案。
ESCALATE_KEYWORDS: tuple[str, ...] = (
    "排查", "诊断", "定位", "根因",
    "跨文档", "多文档", "对比", "区别", "差异",
    "选型", "怎么选", "哪个更", "优劣",
)

# 对比类信号：只需「取两组资料 + 归纳差异」，单 Agent 带 compare_documents 工具即可。
# 实测：走多 Agent 要 131 秒（4 个角色串行），单 Agent 约 20 秒，答案质量相当。
COMPARE_KEYWORDS: tuple[str, ...] = (
    "对比", "区别", "差异", "跨文档", "多文档", "比较", "优劣",
)

# 低于该长度的问题不升级：短问题几乎都是查表（如「选型」「接线图」）
ESCALATE_MIN_LEN = 10


def should_escalate(question: str, mode: str = "auto") -> tuple[bool, str]:
    """判断是否把本轮升级到多 Agent 工作流。返回 (是否升级, 原因)。

    纯规则判定：命中关键词即升级，未命中或过短则不升级。
    「DL/T 645 和 698 的区别」同时含规约号和对比意图，此时多跳意图优先，
    因此不再额外用「精确 token」做拦截。

    模式优先于关键词：
    · fast → 永不升级（用户已明确要快，多 Agent 要多花 3~4 次模型调用）
    · deep → 无条件升级（用户已明确要求深度编排，不必再猜意图）
    · auto → 按关键词判定（默认行为）
    """
    q = (question or "").strip()
    if mode == "fast":
        return False, ""
    if mode == "deep":
        return True, "用户选择深度模式（强制多 Agent 编排）"
    if len(q) < ESCALATE_MIN_LEN:
        return False, ""
    hits = [k for k in ESCALATE_KEYWORDS if k in q]
    if not hits:
        return False, ""
    # 纯对比类不升级多 Agent：单 Agent + compare_documents 足够，延迟低一个数量级
    if all(k in COMPARE_KEYWORDS for k in hits):
        return False, ""
    return True, f"命中多跳信号：{'、'.join(hits[:3])}"


def plan_route(question: str, mode: str = "auto") -> tuple[str, str]:
    """三档路由：multi（多 Agent 编排）/ compare（单 Agent 对比）/ single（普通分流）。

    返回 (档位, 原因)。multi 才走多 Agent 工作流，compare 走单 Agent 并优先用
    compare_documents 取证，避免把「对比两个规约」这种两跳任务拖进 4 角色编排。
    """
    q = (question or "").strip()
    if mode == "deep":
        return "multi", "用户选择深度模式（强制多 Agent 编排）"
    if mode == "fast":
        return "single", ""
    if len(q) < ESCALATE_MIN_LEN:
        return "single", ""
    hits = [k for k in ESCALATE_KEYWORDS if k in q]
    if not hits:
        return "single", ""
    if all(k in COMPARE_KEYWORDS for k in hits):
        return "compare", f"命中对比信号：{'、'.join(hits[:3])}"
    return "multi", f"命中多跳信号：{'、'.join(hits[:3])}"
