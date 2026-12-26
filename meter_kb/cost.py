"""模型调用成本核算：单价表 + 成本估算 + 预算告警。

单价表以「每百万 token 人民币」为单位，输入 / 输出分别计价，覆盖：
  · 对话模型  Qwen2.5-72B（硅基流动 Qwen/Qwen2.5-72B-Instruct）
  · 向量模型  bge-m3（BAAI/bge-m3）
  · 重排模型  bge-reranker-v2-m3（BAAI/bge-reranker-v2-m3）

价格可配置（优先级：环境变量 > 下方字典）：
  · 直接改 PRICES 字典；
  · 环境变量 COST_PRICE_<MODEL_KEY>="输入价,输出价"，
    MODEL_KEY 为模型名转大写、非字母数字字符替换为下划线，例如
    COST_PRICE_BGE_M3="0.1,0"；
  · 环境变量 COST_BUDGET 设置默认预算（人民币），供 check_budget 使用。

未知模型按 0 计价（不臆造价格），保证成本核算只反映已配置模型的真实开销。
"""

from __future__ import annotations

import os
import re

# 每百万 token 单价（元）：模型名 → (输入价, 输出价)
PRICES: dict[str, tuple[float, float]] = {
    # 对话模型（硅基流动 Qwen2.5-72B-Instruct）
    "qwen2.5-72b": (0.60, 1.20),
    # 分级用的轻量对话模型（写作 / 评审 / 返工）；单价为配置值，可用
    # COST_PRICE_QWEN2_5_7B="输入价,输出价" 按实际账单覆盖
    "qwen2.5-7b": (0.30, 0.60),
    # 向量模型（bge-m3，硅基流动按输入计费、无输出）
    "bge-m3": (0.10, 0.0),
    # 重排模型（bge-reranker-v2-m3，按输入计费、无输出）
    "bge-reranker-v2-m3": (0.50, 0.0),
}

# 默认预算（元）：0 表示未设置预算，check_budget 不做告警
DEFAULT_BUDGET: float = float(os.environ.get("COST_BUDGET", "0") or 0)


def _env_key(model_key: str) -> str:
    """把模型名转成环境变量后缀：qwen2.5-72b → QWEN2_5_72B。"""
    return re.sub(r"[^0-9A-Z]+", "_", model_key.upper()).strip("_")


def _apply_env_overrides() -> None:
    """用 COST_PRICE_<MODEL_KEY> 环境变量覆盖字典价格（"输入价,输出价"）。"""
    for key in list(PRICES):
        raw = os.environ.get("COST_PRICE_" + _env_key(key))
        if not raw:
            continue
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        try:
            if len(parts) == 1:
                PRICES[key] = (float(parts[0]), 0.0)
            elif len(parts) >= 2:
                PRICES[key] = (float(parts[0]), float(parts[1]))
        except ValueError:
            continue  # 非法配置忽略，保留字典默认值


_apply_env_overrides()


def _lookup_price(model: str) -> tuple[float, float] | None:
    """按模型名查单价：先精确匹配，再按子串匹配（兼容 Qwen/xxx、-instruct 等后缀）。"""
    name = (model or "").strip().lower()
    if not name:
        return None
    if name in PRICES:
        return PRICES[name]
    # 子串匹配：优先匹配更长的键，避免短键误命中
    for key in sorted(PRICES, key=len, reverse=True):
        if key in name:
            return PRICES[key]
    return None


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """估算一次调用成本（元）：按每百万 token 单价折算。"""
    price = _lookup_price(model)
    if price is None:
        return 0.0
    input_price, output_price = price
    prompt = max(int(prompt_tokens or 0), 0)
    completion = max(int(completion_tokens or 0), 0)
    return (prompt / 1_000_000) * input_price + (completion / 1_000_000) * output_price


def format_cost(amount: float) -> str:
    """格式化金额为人民币字符串，如 ¥0.0023。"""
    amount = float(amount or 0.0)
    if amount == 0:
        return "¥0.0000"
    if amount >= 100:
        return f"¥{amount:.2f}"
    if amount >= 1:
        return f"¥{amount:.3f}"
    if amount >= 0.001:
        return f"¥{amount:.4f}"
    return f"¥{amount:.6f}"


def check_budget(spent: float, budget: float) -> dict:
    """预算校验：返回 {ok, ratio, alert}。

    · ok    ：是否未超预算（spent <= budget）；
    · ratio ：已用占比（spent / budget，预算为 0 时按 0 处理）；
    · alert ：是否触发预警（占比 >= 80% 或已超预算）。
    """
    spent = float(spent or 0.0)
    budget = float(budget or 0.0)
    if budget <= 0:
        # 未设置预算：不告警、不拦截
        return {"ok": True, "ratio": 0.0, "alert": False}
    ratio = spent / budget
    return {
        "ok": spent <= budget,
        "ratio": round(ratio, 4),
        "alert": ratio >= 0.8,
    }


if __name__ == "__main__":  # pragma: no cover 手动自检
    print(estimate_cost("Qwen/Qwen2.5-72B-Instruct", 1_000_000, 500_000))
    print(format_cost(0.0023))
    print(check_budget(90, 100))