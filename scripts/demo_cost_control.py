"""成本控制演示：真实用量记账 / 分级收益 / 预算拦截（项目 A · 电表知识库）。

用途
----
面试问「如何控制成本？」时，能现场跑出下面四组数字，而不是只背结论：

  1) 实时追踪：每次 LLM 调用按真实 usage（input/output token）折算金额，
     账本按模型拆分，并写回 state（total_cost / cost_calls / cost_breakdown）；
  2) 估算兜底：拿不到 usage（结构化输出）时按字符 ÷3 估算，并标 estimated；
  3) 模型分级：强推理用主模型（Qwen2.5-72B），写作 / 评审 / 返工用轻量模型
     （Qwen2.5-7B），按同一批调用量对比分级前后成本；
  4) 预算拦截：累计成本触达 cost_limit 时，三层容错直接 terminate，返回已完成部分。

运行::

    python scripts/demo_cost_control.py

纯标准库 + 本项目 cost/usage 模块，不调用任何真实 LLM、不发网络请求。
单价来自 meter_kb/cost.py 的 PRICES（可按 COST_PRICE_* 覆盖），演示结果可复现。
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass

from meter_kb.cost import PRICES, estimate_cost, format_cost  # noqa: E402
from meter_kb.usage import CostLedger, Usage  # noqa: E402


def _load_failure():
    """按文件路径加载 failure.py（multiagent/__init__.py 依赖 langgraph，本机未安装）。"""
    import importlib.util

    path = _REPO_ROOT / "meter_kb" / "multiagent" / "failure.py"
    name = "meter_kb_multiagent_failure_for_cost_demo"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # @dataclass 需要能按 __module__ 解析
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


_failure = _load_failure()
CostTracker = _failure.CostTracker
FailureRecord = _failure.FailureRecord
decide_failure_action = _failure.decide_failure_action
RetryPolicy = _failure.RetryPolicy

STRONG = "Qwen/Qwen2.5-72B-Instruct"
LITE = "Qwen/Qwen2.5-7B-Instruct"
BUDGET = 0.5  # 元，与 config.AGENT_FAILURE.cost_limit 一致

# 一次典型多 Agent 运行的调用构成（模型, prompt token, completion token, 说明）
RUN_PROFILE = [
    (STRONG, 2_200, 120, "supervisor 调度决策 ×1"),
    (STRONG, 2_600, 130, "supervisor 调度决策 ×2"),
    (STRONG, 3_000, 150, "supervisor 调度决策 ×3"),
    (LITE, 4_200, 700, "writer 撰写"),
    (LITE, 3_800, 200, "reviewer 评审"),
    (LITE, 4_600, 650, "revise 返工"),
    (LITE, 3_600, 180, "reviewer 复审"),
]


def _price(model: str) -> tuple[float, float]:
    name = model.lower()
    for key in sorted(PRICES, key=len, reverse=True):
        if key in name:
            return PRICES[key]
    return (0.0, 0.0)


def scenario_1_real_usage() -> CostLedger:
    """真实 usage 记账：每次调用按真实 token 折算，账本按模型拆分。"""
    print("\n【1】实时追踪：按真实 usage 记账")
    print("-" * 78)
    ledger = CostLedger()
    for model, prompt, completion, note in RUN_PROFILE:
        usage = Usage(prompt=prompt, completion=completion, model=model)
        rec = ledger.add(usage)
        print(f"  {note:<24} {model:<28} {prompt:>5}+{completion:<4} tok  "
              f"{format_cost(rec['cost'])}")
    d = ledger.to_dict()
    print(f"  合计：{d['calls']} 次调用 / {d['totalTokens']} token / "
          f"{format_cost(d['totalCost'])}（真实 {format_cost(d['realCost'])}，"
          f"估算 {format_cost(d['estimatedCost'])}）")
    for item in d["breakdown"]:
        print(f"    · {item['model']:<28} {item['calls']} 次  "
              f"{item['totalTokens']:>6} tok  {format_cost(item['cost'])}")
    return ledger


def scenario_2_estimate_vs_real() -> None:
    """同一批调用：真实 usage vs 字符 ÷3 估算，展示估算的系统性偏差。

    字符 ÷3 隐含假设「1 个汉字 ≈ 1/3 token」，而中文实际约 1 字 ≈ 0.6 token，
    所以按字符反推会系统性低估——这正是要优先用真实 usage 的原因。
    """
    print("\n【2】真实用量 vs 字符估算（同一批调用）")
    print("-" * 78)
    real = CostLedger()
    estimated = CostLedger()
    real_chars_per_token = 1 / 0.6  # 中文约 0.6 token/字 → 1 字 ≈ 1.67 字符
    for model, prompt, completion, _ in RUN_PROFILE:
        real.add(Usage(prompt=prompt, completion=completion, model=model))
        estimated.add(
            None,
            fallback_prompt=int(prompt * real_chars_per_token),
            fallback_completion=int(completion * real_chars_per_token),
            model=model,
        )
    print(f"  真实用量：{format_cost(real.total)}（{real.tokens} token）")
    print(f"  字符估算：{format_cost(estimated.total)}（{estimated.tokens} token）")
    diff = estimated.total - real.total
    pct = (diff / real.total * 100) if real.total else 0.0
    print(f"  误差：{format_cost(diff)}（{pct:+.1f}%）"
          f" → 字符 ÷3 只是兜底，真实用量才是结算依据")


def scenario_3_tiering() -> None:
    """模型分级收益：把 writer/reviewer/revise 换到轻量模型。"""
    print("\n【3】模型分级收益（强推理用 72B，写作/评审/返工用 7B）")
    print("-" * 78)
    strong_only = CostLedger()
    tiered = CostLedger()
    for model, prompt, completion, note in RUN_PROFILE:
        usage = Usage(prompt=prompt, completion=completion, model=model)
        tiered.add(usage)
        # 全部用主模型（未分级时的成本）
        strong_only.add(Usage(prompt=prompt, completion=completion, model=STRONG))

    print(f"  全部用 {STRONG}：{format_cost(strong_only.total)}")
    print(f"  分级后（7B 承担 4 次）：{format_cost(tiered.total)}")
    saved = strong_only.total - tiered.total
    ratio = (saved / strong_only.total * 100) if strong_only.total else 0.0
    print(f"  单次运行节省：{format_cost(saved)}（{ratio:.1f}%）")
    in_price, out_price = _price(LITE)
    print(f"  轻量模型单价：输入 {in_price} 元/百万 token、输出 {out_price} 元/百万 token"
          f"（可在配置中心/环境变量覆盖）")


def scenario_4_budget_cut() -> None:
    """两道闸门分别验证：轮次先兜底；把轮次关掉后，成本上限仍能按住。"""
    print("\n【4】两道闸门：轮次兜底 + 成本兜底")
    print("-" * 78)
    round_profile = [p for p in RUN_PROFILE if p[0] == STRONG][:3] + \
                    [p for p in RUN_PROFILE if p[0] == LITE][:2]

    def simulate(max_iterations: int, label: str) -> None:
        tracker = CostTracker(BUDGET)
        policy = RetryPolicy(2)
        ledger = CostLedger()
        call_no = 0
        for rounds in range(1, 400):  # 防御：最多 400 轮
            for model, prompt, completion, _ in round_profile:
                call_no += 1
                rec = ledger.add(Usage(prompt=prompt, completion=completion, model=model))
                tracker.add(rec["cost"])
                record = FailureRecord(agent="writer", error_type="timeout",
                                       message="模拟超时", attempt=1, at="t")
                decision = decide_failure_action(
                    record, policy, iterations=rounds,
                    max_iterations=max_iterations, cost_tracker=tracker,
                )
                if decision["action"] == "terminate":
                    print(f"  {label}：第 {rounds} 轮 / 第 {call_no} 次调用，"
                          f"累计 {format_cost(tracker.total)}（{tracker.ratio() * 100:.1f}% 预算）")
                    print(f"    触发：{decision['reason']}；next={decision['next']}，"
                          f"返回已完成部分")
                    return
        print(f"  {label}：模拟 400 轮仍未触顶（累计 {format_cost(tracker.total)}）")

    simulate(10, "① 轮次上限 10")
    simulate(10 ** 6, "② 轮次上限放开（只剩成本闸门）")


def scenario_5_worst_case() -> None:
    """轮次 / 重试上限对成本的影响：最坏情况估算，说明两道闸门的分工。"""
    print("\n【5】最坏情况：10 轮上限 + 单节点 2 次重试")
    print("-" * 78)
    per_call = estimate_cost(STRONG, 4_000, 300)
    normal = sum(estimate_cost(m, p, c) for m, p, c, _ in RUN_PROFILE)
    worst = per_call * 30  # 每轮 3 次调度 × 10 轮
    print(f"  单次主模型调用（4k 输入 + 300 输出）：{format_cost(per_call)}")
    print(f"  正常一轮（{len(RUN_PROFILE)} 次调用）：{format_cost(normal)}")
    print(f"  最坏（每轮 3 次调度 × 10 轮 = 30 次）：{format_cost(worst)}")
    print(f"  → 10 轮上限把成本锁在 {format_cost(worst)} 以内（约预算的 "
          f"{worst / BUDGET * 100:.0f}%）；0.5 元上限是第二道闸门，"
          f"只在轮次失效 / 上下文异常膨胀时触发")


def main() -> None:
    print("=" * 78)
    print("成本控制演示：真实用量记账 / 分级收益 / 预算拦截")
    print("=" * 78)
    print(f"单价表：{ {k: v for k, v in PRICES.items()} }")
    print(f"单任务预算：{BUDGET} 元（config.AGENT_FAILURE.cost_limit）")
    ledger = scenario_1_real_usage()
    scenario_2_estimate_vs_real()
    scenario_3_tiering()
    scenario_4_budget_cut()
    scenario_5_worst_case()
    print("\n" + "=" * 78)
    print(f"账本快照：{ledger.to_dict()['totalCost']} 元 / {ledger.calls} 次调用")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
