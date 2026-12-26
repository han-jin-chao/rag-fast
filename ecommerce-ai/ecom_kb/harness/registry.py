"""评测指标插件注册表：函数式注册 + 装饰器注册，导入即注册。

契约：指标函数签名 ``fn(pred, gold, **kw) -> float``。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .types import MetricSpec


class MetricRegistry:
    """指标注册表：按名字解析，支持 ``@register_metric("x")`` 装饰器写法。"""

    def __init__(self) -> None:
        self._metrics: dict[str, MetricSpec] = {}

    def register_metric(
        self,
        name: str,
        fn: Callable[..., Any] | None = None,
        description: str = "",
    ):
        """注册指标；fn 为 None 时作为装饰器返回。"""
        if fn is None:

            def _decorator(func: Callable[..., Any]):
                self.register_metric(name, func, description)
                return func

            return _decorator
        if not callable(fn):
            raise TypeError(f"指标必须是可调用对象：{name}")
        self._metrics[str(name)] = MetricSpec(str(name), fn, description or "")
        return fn

    def get_metric(self, name: str) -> Callable[..., Any]:
        """取指标函数；未注册抛 KeyError 并列出可用指标。"""
        spec = self._metrics.get(str(name))
        if spec is None:
            raise KeyError(
                f"未注册的指标：{name}；可用指标：{', '.join(sorted(self._metrics)) or '无'}"
            )
        return spec.fn

    def list_metrics(self) -> list[dict[str, str]]:
        """列出全部指标（按注册顺序）。"""
        return [spec.to_dict() for spec in self._metrics.values()]

    def metric_names(self) -> list[str]:
        return list(self._metrics.keys())


# 模块级单例：全项目共享同一注册表
registry = MetricRegistry()

# 便捷函数：直接暴露任务要求的三个入口
register_metric = registry.register_metric
get_metric = registry.get_metric
list_metrics = registry.list_metrics
