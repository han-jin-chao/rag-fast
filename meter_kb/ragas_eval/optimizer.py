"""评测结果驱动的优化引擎：把 RAGAS 指标翻译成可执行的配置调整建议。

两种模式：
  · 手动触发：页面点「一键优化」，展示建议清单后由管理员勾选确认应用；
  · 规则自动：评测完成后按内置规则自动判定，命中即写入运行时配置中心
    （data/runtime_config.json），下一轮检索/问答立即生效。

规则全部声明式（RULES），每条含：适用指标、阈值方向、动作（对哪一段配置改成什么值）、
生效方式（固定值 / 按比例缩放）与理由模板，便于前端直接渲染成可读的优化报告。
"""

from __future__ import annotations

import json

from .. import config as _cfg


def _round(value, digits: int = 4):
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# 规则定义
# --------------------------------------------------------------------------- #
# action 结构：{段: {键: {"value": 固定值} 或 {"scale": 比例, "min": 下限, "max": 上限}}}
RULES: list[dict] = [
    {
        "id": "recall_boost",
        "name": "召回不足 → 扩大召回窗口",
        "metric": "context_recall",
        "op": "<",
        "threshold": 0.5,
        "level": "warning",
        "reason": "上下文召回率偏低，说明相关片段没有被充分取回，扩大粗召回与精排窗口通常能直接改善。",
        "patch": {
            "rag": {
                "deep": {
                    "retrieve_top_k": {"scale": 1.5, "min": 40, "max": 80},
                    "rerank_top_k": {"scale": 1.4, "min": 15, "max": 40},
                }
            }
        },
    },
    {
        "id": "precision_tighten",
        "name": "上下文精确率低 → 收紧精排",
        "metric": "context_precision",
        "op": "<",
        "threshold": 0.5,
        "level": "warning",
        "reason": "召回片段里噪声占比过高，减少精排保留块数可提升喂给模型的上下文纯度。",
        "patch": {
            "rag": {
                "deep": {"rerank_top_k": {"scale": 0.7, "min": 5, "max": 20}},
            },
            "token": {"context_token_budget": {"scale": 0.85, "min": 3000, "max": 8000}},
        },
    },
    {
        "id": "faithfulness_grounding",
        "name": "忠实度低 → 增强上下文 grounding",
        "metric": "faithfulness",
        "op": "<",
        "threshold": 0.6,
        "level": "critical",
        "reason": "答案与检索依据一致性不足，适当放宽上下文预算并加强缓存隔离，让模型拿到更完整的证据。",
        "patch": {
            "token": {"context_token_budget": {"scale": 1.3, "min": 6000, "max": 12000}},
            "rag": {"deep": {"rerank_top_k": {"scale": 1.2, "min": 15, "max": 30}}},
        },
    },
    {
        "id": "hallucination_trim",
        "name": "幻觉率偏高 → 压缩上下文",
        "metric": "hallucinationRate",
        "op": ">",
        "threshold": 0.4,
        "level": "critical",
        "reason": "无依据内容偏多，收紧上下文预算可降低模型自由发挥空间。",
        "patch": {
            "token": {
                "trim_context": {"value": True},
                "context_token_budget": {"scale": 0.7, "min": 2000, "max": 6000},
            }
        },
    },
    {
        "id": "relevancy_prompt",
        "name": "答案相关性低 → 强化直答提示词",
        "metric": "answer_relevancy",
        "op": "<",
        "threshold": 0.6,
        "level": "warning",
        "reason": "答案偏离提问意图，在系统提示词中追加「先结论后依据、避免发散」的约束。",
        "patch": {
            "agent": {
                "system_prompt": {
                    "append": "\n【作答约束】先给出直接结论，再列依据；不要展开与提问无关的背景知识。"
                }
            }
        },
    },
    {
        "id": "fast_mode_rerank",
        "name": "快速模式命中率低 → 开启轻量精排",
        "metric": "recallAtK",
        "op": "<",
        "threshold": 0.7,
        "level": "info",
        "reason": "快速模式未做精排导致排序质量不足，在快模式启用 rerank 并用较小 top_n 控制延迟。",
        "patch": {
            "rag": {
                "fast": {
                    "use_rerank": {"value": True},
                    "rerank_top_k": {"value": 8},
                }
            }
        },
    },
]


def _compare(value, op: str, threshold: float) -> bool:
    if value is None:
        return False
    if op == "<":
        return value < threshold
    if op == "<=":
        return value <= threshold
    if op == ">":
        return value > threshold
    if op == ">=":
        return value >= threshold
    return False


def _resolve_action(current, spec: dict) -> tuple:
    """把动作规格解析为具体值，返回 (新值, 描述)。"""
    if "value" in spec:
        return spec["value"], f"固定为 {spec['value']}"
    if "append" in spec and isinstance(current, str):
        text = spec["append"]
        new = current if text in current else current + text
        return new, "追加约束文本"
    scale = float(spec.get("scale", 1.0))
    try:
        base = float(current)
    except (TypeError, ValueError):
        return None, "当前值不可缩放"
    low = spec.get("min")
    high = spec.get("max")
    new = base * scale
    if low is not None:
        new = max(float(low), new)
    if high is not None:
        new = min(float(high), new)
    new = int(new) if float(new).is_integer() else round(new, 4)
    return new, f"按 ×{scale} 缩放（区间 {low}~{high}）"


def _patch_value(cfg: dict, key: str, spec: dict):
    """计算单个覆盖值，返回 (新值, 旧值, 描述)；无法解析返回 None。"""
    current = cfg.get(key)
    if current is None:
        return None
    new, desc = _resolve_action(current, spec)
    if new is None or new == current:
        return None
    return new, current, desc


def suggest(run: dict) -> list[dict]:
    """基于一次评测 run 生成优化建议（只读，不落盘）。"""
    summary = (run or {}).get("summary") or {}
    avg = summary.get("avg") or {}
    out: list[dict] = []
    for rule in RULES:
        value = _round(avg.get(rule["metric"]))
        if not _compare(value, rule["op"], float(rule["threshold"])):
            continue
        changes: list[dict] = []
        for section, keys in rule["patch"].items():
            # RAG 规则按模式分别给出动作：patch.rag.deep / patch.rag.fast
            if section == "rag":
                for mode, key_map in keys.items():
                    mode_cfg = _effective_section("rag").get(mode, {})
                    for key, spec in key_map.items():
                        resolved = _patch_value(mode_cfg, key, spec)
                        if resolved:
                            new, old, desc = resolved
                            changes.append(
                                {"section": section, "mode": mode, "key": key,
                                 "old": old, "new": new, "desc": desc}
                            )
                continue
            for key, spec in keys.items():
                resolved = _patch_value(_effective_section(section), key, spec)
                if resolved:
                    new, old, desc = resolved
                    changes.append(
                        {"section": section, "key": key, "old": old, "new": new, "desc": desc}
                    )
        if not changes:
            continue
        out.append(
            {
                "ruleId": rule["id"],
                "name": rule["name"],
                "level": rule["level"],
                "metric": rule["metric"],
                "observed": value,
                "threshold": rule["threshold"],
                "reason": rule["reason"],
                "changes": changes,
            }
        )
    return out


def _effective_section(section: str) -> dict:
    """读取当前生效配置中某一段的字典，用于计算缩放基数。"""
    if section == "chat":
        return _cfg.CHAT
    if section == "embedding":
        return _cfg.EMBEDDING
    if section == "rerank":
        return _cfg.RERANK
    if section == "token":
        return _cfg.TOKEN_METER
    if section == "ragas":
        return _cfg.RAGAS
    if section == "agent":
        return {
            "max_tool_calls": _cfg.MAX_TOOL_CALLS,
            "recursion_limit": _cfg.AGENT_RECURSION_LIMIT,
            "system_prompt": _cfg.SYSTEM_PROMPT,
            "rag_system_prompt": _cfg.RAG_SYSTEM_PROMPT,
        }
    if section == "rag":
        return {
            mode: {
                "retrieve_top_k": c.retrieve_top_k,
                "use_rerank": c.use_rerank,
                "rerank_top_k": c.rerank_top_k,
            }
            for mode, c in _cfg.RETRIEVE_MODES.items()
        }
    return {}


def apply_suggestions(suggestions: list[dict], selected: list[str] | None = None) -> dict:
    """应用建议到运行时配置中心，返回落盘摘要。selected 为空表示全部应用。"""
    chosen = [s for s in suggestions if not selected or s["ruleId"] in selected]
    changes = [c for s in chosen for c in s.get("changes", [])]
    if not changes:
        return {"applied": 0, "patch": {}, "message": "没有需要应用的变更"}
    # rag 段按模式归集（建议明细里已带 mode）
    patch: dict = {}
    for ch in changes:
        sec = ch["section"]
        if sec == "rag":
            patch.setdefault("rag", {}).setdefault(ch.get("mode") or "deep", {})[ch["key"]] = ch["new"]
        else:
            patch.setdefault(sec, {})[ch["key"]] = ch["new"]
    saved = _cfg.save_runtime_config(patch)
    return {
        "applied": len(chosen),
        "changes": changes,
        "patch": patch,
        "savedSections": sorted(saved.keys()),
    }


def auto_optimize(run: dict) -> dict:
    """评测后自动优化：按 RAGAS.auto_optimize_mode 决定只建议还是直接落盘。"""
    suggestions = suggest(run)
    result = {
        "suggested": len(suggestions),
        "mode": _cfg.RAGAS.get("auto_optimize_mode", "suggest"),
        "applied": 0,
        "changes": [],
    }
    if not suggestions:
        return result
    if result["mode"] == "apply":
        applied = apply_suggestions(suggestions)
        result.update({"applied": applied["applied"], "changes": applied["changes"]})
    return result


def rules_status() -> list[dict]:
    """返回规则清单及当前指标是否命中的自检信息（供前端展示）。"""
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "level": r["level"],
            "metric": r["metric"],
            "condition": f"{r['metric']} {r['op']} {r['threshold']}",
            "reason": r["reason"],
            "patch": r["patch"],
        }
        for r in RULES
    ]


# --------------------------------------------------------------------------- #
# 可视化聚合
# --------------------------------------------------------------------------- #
def _normalize_row(row: dict) -> dict:
    """兼容两种 run 形态：评测内存对象（runId/summary）与 store 列表行（id/metrics_json）。"""
    if "metrics_json" in row:
        try:
            summary = json.loads(row.get("metrics_json") or "{}")
        except (TypeError, ValueError):
            summary = {}
        return {
            "runId": row.get("id"),
            "createdAt": row.get("created_at"),
            "mode": row.get("mode"),
            "k": row.get("k"),
            "summary": summary,
            "dataset": {"name": row.get("dataset_name")},
        }
    return row


def build_dashboard(runs: list[dict]) -> dict:
    """把历史 run 聚合成前端仪表盘需要的全部数据结构。"""
    ordered = sorted((_normalize_row(r) for r in runs), key=lambda r: r.get("createdAt") or "")
    trend: list[dict] = []
    for r in ordered:
        avg = ((r.get("summary") or {}).get("avg")) or {}
        point = {
            "runId": r.get("runId"),
            "time": r.get("createdAt"),
            "passRate": (r.get("summary") or {}).get("passRate"),
        }
        for name in _cfg.RAGAS["metrics"]:
            point[name] = avg.get(name)
        trend.append(point)

    latest = ordered[-1] if ordered else None
    cases = (latest or {}).get("cases") or []
    if latest and not cases:
        # store 列表行不含逐用例明细，回查一次拿雷达图所需的分数分布
        try:
            from . import runner

            detail = runner.get_run(latest.get("runId"))
            if detail:
                cases = detail.get("cases") or []
        except Exception:  # noqa: BLE001 仪表盘聚合失败不能影响页面
            pass
    metric_names = list(_cfg.RAGAS["metrics"]) + [
        "bleu",
        "rougeL",
        "citationAccuracy",
        "hallucinationRate",
        "recallAtK",
    ]
    radar = []
    for name in metric_names:
        vals = [
            ((c.get("scores") or {}).get(name))
            for c in cases
            if ((c.get("scores") or {}).get(name)) is not None
        ]
        radar.append(
            {
                "metric": name,
                "avg": _round(sum(vals) / len(vals)) if vals else None,
                "min": _round(min(vals)) if vals else None,
                "max": _round(max(vals)) if vals else None,
            }
        )

    groups = ((latest or {}).get("summary") or {}).get("byGroup") or {}
    return {
        "runCount": len(ordered),
        "trend": trend,
        "radar": radar,
        "latest": latest,
        "groups": groups,
        "gateRules": _cfg.RAGAS.get("gate"),
        "autoOptimize": _cfg.RAGAS.get("auto_optimize"),
        "autoOptimizeMode": _cfg.RAGAS.get("auto_optimize_mode"),
    }
