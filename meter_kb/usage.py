"""LLM 用量与成本记账：真实用量优先、字符估算兜底、未知模型按 0 计价。

多 Agent 编排过去用「字符数 ÷ 3」粗略估算 token，无法反映 LLM 真实开销。
本模块在拿到 LLM 返回的真实 token 用量时优先采用，拿不到才退回字符估算，
并按模型分别记账，便于按模型拆分成本与预算。

设计要点：
  · 真实用量优先：LangChain 消息的 usage_metadata / response_metadata 等形态；
  · 估算兜底：无真实用量时用 fallback 字符数 ÷ 3 估 token，并标记 estimated；
  · 未知模型按 0 计价：价格由 meter_kb.cost.estimate_cost 决定，不臆造价格。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from meter_kb.cost import estimate_cost

# 字符转 token 的兜底换算比例：中英文混排下约 3 字符 ≈ 1 token
CHARS_PER_TOKEN = 3


def _as_int(value) -> int:
    """安全转 int：None / 非法字符串按 0，负值归 0。"""
    if value is None:
        return 0
    try:
        return max(int(float(value)), 0)
    except (TypeError, ValueError):
        return 0


def _first(mapping: dict, *keys: str):
    """返回映射中第一个非 None 的键值，全部缺失返回 None。"""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _model_from_mapping(mapping) -> str:
    """从映射中读取模型名（兼容 model_name / model / modelName）。"""
    if not isinstance(mapping, dict):
        return ""
    value = _first(mapping, "model_name", "model", "modelName")
    return str(value).strip() if value is not None else ""


def _usage_from_mapping(mapping) -> Usage:
    """从单一映射中提取 Usage：支持 input/output 与 prompt/completion 两套键。"""
    usage = Usage()
    if not isinstance(mapping, dict):
        return usage
    usage.prompt = _as_int(_first(mapping, "input_tokens", "prompt_tokens", "promptTokens"))
    usage.completion = _as_int(
        _first(mapping, "output_tokens", "completion_tokens", "completionTokens")
    )
    usage.model = _model_from_mapping(mapping)
    # 只有 total 与 completion 时反推 prompt（不小于 0）
    total = _as_int(_first(mapping, "total_tokens", "totalTokens"))
    if usage.prompt == 0 and total > 0 and usage.completion > 0:
        usage.prompt = max(total - usage.completion, 0)
    return usage


@dataclass
class Usage:
    """一次 LLM 调用的 token 用量。"""

    prompt: int = 0
    completion: int = 0
    model: str = ""

    @property
    def total(self) -> int:
        """prompt 与 completion 之和。"""
        return self.prompt + self.completion

    @property
    def is_real(self) -> bool:
        """是否为真实用量（prompt 或 completion 至少一项大于 0）。"""
        return self.prompt > 0 or self.completion > 0


def extract_usage(message) -> Usage:
    """从 LangChain 消息对象或 dict 中提取真实用量，全缺返回 Usage()。

    支持的形态（按优先级）：
      1) message.usage_metadata = {"input_tokens", "output_tokens", "total_tokens", "model_name"}
      2) message.response_metadata = {"token_usage": {"prompt_tokens", "completion_tokens", "total_tokens"}, "model_name"}
      3) message.response_metadata = {"usage": {...}} 或 response_metadata 本身含 prompt_tokens/completion_tokens
      4) dict 形态（键同上）
    值可能是 None / 字符串数字，安全转 int（失败按 0）；
    prompt 缺失但 total 与 completion 都有时，prompt = total - completion（不小于 0）。
    """
    if message is None:
        return Usage()

    if isinstance(message, dict):
        usage_meta = message.get("usage_metadata")
        response_meta = message.get("response_metadata")
        direct = message
    else:
        usage_meta = getattr(message, "usage_metadata", None)
        response_meta = getattr(message, "response_metadata", None)
        direct = None

    # 1) usage_metadata 形态
    result = _usage_from_mapping(usage_meta)
    if result.is_real:
        return result

    # 2) response_metadata 内的 token_usage / usage 形态
    if isinstance(response_meta, dict):
        for key in ("token_usage", "usage"):
            candidate = response_meta.get(key)
            if isinstance(candidate, dict):
                result = _usage_from_mapping(candidate)
                if not result.model:
                    result.model = _model_from_mapping(response_meta)
                if result.is_real:
                    return result
        # 3) response_metadata 本身含 prompt_tokens/completion_tokens
        result = _usage_from_mapping(response_meta)
        if result.is_real:
            return result

    # 4) dict 消息本身
    if direct is not None:
        result = _usage_from_mapping(direct)
        if result.is_real:
            return result

    return Usage()


def cost_of(usage: Usage) -> float:
    """按真实用量核算成本（元）：委托 meter_kb.cost.estimate_cost。"""
    return estimate_cost(usage.model, usage.prompt, usage.completion)


@dataclass
class CostLedger:
    """单次运行的成本账本：真实用量优先，估算兜底，按模型拆分。"""

    _records: list[dict] = field(default_factory=list, repr=False)

    def add(
        self,
        usage: Usage | None = None,
        *,
        fallback_prompt: int = 0,
        fallback_completion: int = 0,
        model: str = "",
    ) -> dict:
        """记一笔调用。

        真实用量（usage.is_real）→ 用真实 token；否则用 fallback 字符数 ÷3 估 token，
        并标记 estimated=True。返回本次记录 {"model","prompt","completion","cost","estimated"}。
        model 为空时用 usage.model；都为空则记 "unknown"。
        """
        usage = usage or Usage()
        resolved_model = (model or usage.model or "").strip() or "unknown"
        estimated = not usage.is_real

        if usage.is_real:
            prompt = usage.prompt
            completion = usage.completion
        else:
            prompt = max(_as_int(fallback_prompt), 0) // CHARS_PER_TOKEN
            completion = max(_as_int(fallback_completion), 0) // CHARS_PER_TOKEN

        record = {
            "model": resolved_model,
            "prompt": prompt,
            "completion": completion,
            "cost": estimate_cost(resolved_model, prompt, completion),
            "estimated": estimated,
        }
        self._records.append(record)
        return dict(record)

    @property
    def total(self) -> float:
        """累计成本（元）。"""
        return round(sum(r["cost"] for r in self._records), 6)

    @property
    def calls(self) -> int:
        """调用次数。"""
        return len(self._records)

    @property
    def tokens(self) -> int:
        """累计 token（prompt + completion）。"""
        return sum(r["prompt"] + r["completion"] for r in self._records)

    @property
    def real_cost(self) -> float:
        """真实用量部分的成本（元）。"""
        return round(sum(r["cost"] for r in self._records if not r["estimated"]), 6)

    @property
    def estimated_cost(self) -> float:
        """字符估算部分的成本（元）。"""
        return round(sum(r["cost"] for r in self._records if r["estimated"]), 6)

    def breakdown(self) -> list[dict]:
        """按模型聚合：按 cost 降序返回每模型的调用数、token 与成本。"""
        grouped: dict[str, dict] = {}
        for record in self._records:
            group = grouped.setdefault(
                record["model"],
                {
                    "model": record["model"],
                    "calls": 0,
                    "prompt": 0,
                    "completion": 0,
                    "cost": 0.0,
                    "estimatedCalls": 0,
                },
            )
            group["calls"] += 1
            group["prompt"] += record["prompt"]
            group["completion"] += record["completion"]
            group["cost"] += record["cost"]
            if record["estimated"]:
                group["estimatedCalls"] += 1

        rows = [
            {
                "model": g["model"],
                "calls": g["calls"],
                "prompt": g["prompt"],
                "completion": g["completion"],
                "totalTokens": g["prompt"] + g["completion"],
                "cost": round(g["cost"], 6),
                "estimatedCalls": g["estimatedCalls"],
            }
            for g in grouped.values()
        ]
        rows.sort(key=lambda row: row["cost"], reverse=True)
        return rows

    def to_dict(self) -> dict:
        """汇总为可序列化字典，金额 round 到 6 位。"""
        return {
            "totalCost": self.total,
            "calls": self.calls,
            "totalTokens": self.tokens,
            "realCost": self.real_cost,
            "estimatedCost": self.estimated_cost,
            "breakdown": self.breakdown(),
        }

    def budget_status(self, limit: float) -> dict:
        """预算状态；limit<=0 表示不限制，exceeded=False、remaining=inf、ratio=0.0。"""
        spent = self.total
        limit = float(limit or 0.0)
        if limit <= 0:
            return {
                "limit": limit,
                "spent": spent,
                "remaining": math.inf,
                "ratio": 0.0,
                "exceeded": False,
            }
        return {
            "limit": limit,
            "spent": spent,
            "remaining": round(limit - spent, 6),
            "ratio": round(spent / limit, 4),
            "exceeded": spent > limit,
        }

    def reset(self) -> None:
        """清空账本。"""
        self._records.clear()
