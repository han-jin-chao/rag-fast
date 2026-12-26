"""数据质量：去重、统计、按 group 分层划分、逐条质检。"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict

from .schema import ToolSpec, load_tool_specs, validate_args

# 归一化时保留中文、字母、数字，其余（标点、空白、下划线）全部丢弃
_NON_WORD_RE = re.compile(r"[\W_]+", re.UNICODE)


def normalize_question(text: str) -> str:
    """问题归一化：小写 + 去掉标点与空白，用于去重比对。"""
    return _NON_WORD_RE.sub("", (text or "").lower())


def _question_key(sample: dict) -> str:
    """去重键：问题归一化后的 sha1（问题为空时退回参数 JSON）。"""
    normalized = normalize_question(sample.get("question", ""))
    if not normalized:
        normalized = "args:" + str(sorted((sample.get("args") or {}).items()))
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


def dedup(samples: list[dict]) -> tuple[list[dict], list[dict]]:
    """按问题去重，保留先出现的一条。

    返回 (保留列表, 丢弃列表)；丢弃列表里是原始样本，便于排查。
    """
    seen: set[str] = set()
    kept: list[dict] = []
    dropped: list[dict] = []
    for sample in samples:
        key = _question_key(sample)
        if key in seen:
            dropped.append(sample)
        else:
            seen.add(key)
            kept.append(sample)
    return kept, dropped


def _primary_tool(sample: dict) -> str:
    tools = sample.get("tools") or []
    return tools[0] if tools else ""


def stats(samples: list[dict]) -> dict:
    """统计总数、synthetic 占比、工具覆盖、长度与分组分布。"""
    total = len(samples)
    synthetic = sum(1 for sample in samples if sample.get("synthetic"))
    lengths = [len(sample.get("question") or "") for sample in samples]
    tool_counter: Counter[str] = Counter()
    group_counter: Counter[str] = Counter()
    for sample in samples:
        for tool in sample.get("tools") or []:
            tool_counter[tool] += 1
        group_counter[sample.get("group") or "未分组"] += 1
    return {
        "total": total,
        "synthetic": synthetic,
        "syntheticRatio": round(synthetic / total, 4) if total else 0.0,
        "toolCoverage": dict(sorted(tool_counter.items())),
        "toolCount": len(tool_counter),
        "avgLength": round(sum(lengths) / total, 1) if total else 0.0,
        "maxLength": max(lengths) if lengths else 0,
        "groupDistribution": dict(sorted(group_counter.items())),
    }


def split(
    samples: list[dict],
    seed: int = 42,
    ratio: tuple[float, float, float] = (0.7, 0.1, 0.2),
) -> dict:
    """按 (group, 工具) 分层划分 train / valid / test。

    每个桶内先按 seed 打乱，再按 ratio 切分；样本数 >= 5 的桶保证 valid / test
    各至少 1 条，因此每个工具都会出现在三个集合里。样本太少的桶全部进 train，
    并在 report.notes 里标注。
    """
    import random  # 局部导入，保持模块轻量

    rng = random.Random(seed)
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for sample in samples:
        buckets[(sample.get("group") or "", _primary_tool(sample))].append(sample)

    train: list[dict] = []
    valid: list[dict] = []
    test: list[dict] = []
    notes: list[str] = []

    for key in sorted(buckets):
        items = list(buckets[key])
        rng.shuffle(items)
        count = len(items)
        if count >= 5:
            n_test = max(1, round(count * ratio[2]))
            n_valid = max(1, round(count * ratio[1]))
            if n_valid + n_test >= count:
                n_test = max(1, n_test)
                n_valid = max(1, count - n_test - 1)
            n_train = count - n_valid - n_test
        else:
            n_train, n_valid, n_test = count, 0, 0
            notes.append(f"样本过少（{count} 条），仅进 train：{key[0]}/{key[1]}")
        train.extend(items[:n_train])
        valid.extend(items[n_train : n_train + n_valid])
        test.extend(items[n_train + n_valid :])

    report = {
        "train": len(train),
        "valid": len(valid),
        "test": len(test),
        "toolPresence": {
            tool: {
                "train": sum(1 for s in train if tool in (s.get("tools") or [])),
                "valid": sum(1 for s in valid if tool in (s.get("tools") or [])),
                "test": sum(1 for s in test if tool in (s.get("tools") or [])),
            }
            for tool in sorted({t for s in samples for t in (s.get("tools") or [])})
        },
        "notes": notes,
    }
    return {"train": train, "valid": valid, "test": test, "report": report}


def check(samples: list[dict], specs: list[ToolSpec] | None = None) -> list[dict]:
    """逐条校验工具在白名单、参数合法；返回问题清单（不抛异常）。

    多工具样本只校验首个工具（参数属于该次调用）。
    """
    spec_map = {spec.name: spec for spec in (specs or load_tool_specs())}
    issues: list[dict] = []
    for sample in samples:
        tools = sample.get("tools") or []
        if not tools:
            issues.append(
                {"id": sample.get("id"), "tool": "", "reason": "样本没有工具"}
            )
            continue
        tool = tools[0]
        spec = spec_map.get(tool)
        if spec is None:
            issues.append(
                {"id": sample.get("id"), "tool": tool, "reason": "工具不在白名单"}
            )
            continue
        ok, reason = validate_args(spec, sample.get("args") or {})
        if not ok:
            issues.append({"id": sample.get("id"), "tool": tool, "reason": reason})
    return issues
