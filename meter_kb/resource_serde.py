"""图状态序列化兜底：运行时资源（索引 / 守卫 / 账本）不可 msgpack 序列化。

checkpointer 落盘前把这些键替换为 None；恢复执行时由调用方通过
`meter_kb.multiagent.build_runtime_resources()` + `set_runtime()` 重新注入。

单独成模块（不放在 memory/ 下）是为了让纯标准库测试可以直接导入，
不触发 memory 包对 langchain 的重型依赖。
"""

from __future__ import annotations

from typing import Any

# 图状态里的运行时资源：持有线程 / 外部客户端，无法 msgpack 序列化。
RESOURCE_KEYS = frozenset({
    "_index",          # Milvus 检索索引
    "loop_guard",      # LoopGuard（内含线程）
    "retry_policy",    # RetryPolicy 实例
    "cost_tracker",    # CostTracker 实例
    "research_worker", # 编译后的 langchain agent
})

# 裸对象（不在 dict 键下）也按类型名剥离，兜住 Command(update=...) 等写入路径
RESOURCE_TYPE_NAMES = frozenset({
    "LoopGuard", "RetryPolicy", "CostTracker", "CostLedger",
})


def _strip_resources(obj: Any) -> Any:
    """递归剥离资源对象。

    只在 checkpoint 的 `channel_values` 里按 key 剥离——`channel_versions` 等
    结构恰好也用同一批键名，误剥会让版本号变 None 导致恢复失败。
    """
    if isinstance(obj, dict):
        if isinstance(obj.get("channel_values"), dict):
            out = dict(obj)
            out["channel_values"] = {
                k: (None if k in RESOURCE_KEYS else _strip_resources(v))
                for k, v in obj["channel_values"].items()
            }
            return out
        return {k: _strip_resources(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_resources(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_strip_resources(v) for v in obj)
    if type(obj).__name__ in RESOURCE_TYPE_NAMES:
        return None
    return obj


class ResourceSafeSerde:
    """序列化兜底：资源对象不可序列化时，剥离后重试，保证 checkpointer 可用。"""

    def __init__(self, inner):
        self._inner = inner

    def dumps_typed(self, obj: Any):
        try:
            return self._inner.dumps_typed(obj)
        except Exception:  # noqa: BLE001 资源对象触发 TypeError，剥离后重试
            return self._inner.dumps_typed(_strip_resources(obj))

    def loads_typed(self, data):
        return self._inner.loads_typed(data)
