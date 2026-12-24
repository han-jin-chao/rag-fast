"""评测 Harness 插件注册表：指标 / 目标 / 数据集三类扩展点统一登记。

契约：
  · 指标函数：fn(sample: HarnessSample, output: TargetOutput) -> float | None
  · 目标工厂：factory(**kwargs) -> Target，Target 需有 run(sample) -> TargetOutput
  · 数据集 loader：loader(**kwargs) -> list[HarnessSample]

模块级单例 `registry` 全局共享；内置项在 metrics / targets / datasets 模块导入时注册。
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class MetricSpec:
    name: str
    fn: Callable[..., Any]
    description: str = ""


@dataclass
class TargetSpec:
    name: str
    factory: Callable[..., Any]
    description: str = ""


@dataclass
class DatasetSpec:
    name: str
    loader: Callable[..., Any]
    description: str = ""


class Registry:
    """插件注册表：支持函数 / 装饰器两种注册方式，按名字解析。"""

    def __init__(self) -> None:
        self._metrics: dict[str, MetricSpec] = {}
        self._targets: dict[str, TargetSpec] = {}
        self._datasets: dict[str, DatasetSpec] = {}

    # ------------------------------------------------------------------ #
    # 指标
    # ------------------------------------------------------------------ #
    def register_metric(
        self, name: str, fn: Callable[..., Any] | None = None, description: str = ""
    ):
        """注册指标；可当装饰器用（@registry.register_metric("x", description="...")）。"""
        if fn is None:

            def _deco(func: Callable[..., Any]):
                self.register_metric(name, func, description)
                return func

            return _deco
        if not callable(fn):
            raise TypeError(f"指标必须是可调用对象：{name}")
        self._metrics[str(name)] = MetricSpec(str(name), fn, description or "")
        return fn

    def metric(self, name: str) -> Callable[..., Any]:
        spec = self._metrics.get(name)
        if spec is None:
            raise KeyError(
                f"未注册的指标：{name}；可用指标：{', '.join(sorted(self._metrics)) or '无'}"
            )
        return spec.fn

    def metrics(self) -> dict[str, dict[str, str]]:
        """返回 {name: {"name", "description"}}（按注册顺序）。"""
        return {
            n: {"name": s.name, "description": s.description}
            for n, s in self._metrics.items()
        }

    # ------------------------------------------------------------------ #
    # 目标
    # ------------------------------------------------------------------ #
    def register_target(
        self, name: str, factory: Callable[..., Any] | None = None, description: str = ""
    ):
        if factory is None:

            def _deco(func: Callable[..., Any]):
                self.register_target(name, func, description)
                return func

            return _deco
        if not callable(factory):
            raise TypeError(f"目标工厂必须是可调用对象：{name}")
        self._targets[str(name)] = TargetSpec(str(name), factory, description or "")
        return factory

    def build_target(self, name: str, **kwargs: Any) -> Any:
        spec = self._targets.get(name)
        if spec is None:
            raise KeyError(
                f"未注册的目标：{name}；可用目标：{', '.join(sorted(self._targets)) or '无'}"
            )
        target = spec.factory(**kwargs)
        if not callable(getattr(target, "run", None)):
            raise TypeError(f"目标 {name} 的实例缺少 run(sample) 方法")
        return target

    def targets(self) -> dict[str, dict[str, str]]:
        return {
            n: {"name": s.name, "description": s.description}
            for n, s in self._targets.items()
        }

    def target_params(self, name: str) -> set[str] | None:
        """目标工厂接受的参数名集合；接受 **kwargs 时返回 None（表示不限制）。"""
        spec = self._targets.get(name)
        if spec is None:
            return None
        try:
            sig = inspect.signature(spec.factory)
        except (TypeError, ValueError):
            return None
        params: set[str] = set()
        for p in sig.parameters.values():
            if p.kind == inspect.Parameter.VAR_KEYWORD:
                return None
            if p.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ):
                params.add(p.name)
        return params

    # ------------------------------------------------------------------ #
    # 数据集
    # ------------------------------------------------------------------ #
    def register_dataset(
        self, name: str, loader: Callable[..., Any] | None = None, description: str = ""
    ):
        if loader is None:

            def _deco(func: Callable[..., Any]):
                self.register_dataset(name, func, description)
                return func

            return _deco
        if not callable(loader):
            raise TypeError(f"数据集 loader 必须是可调用对象：{name}")
        self._datasets[str(name)] = DatasetSpec(str(name), loader, description or "")
        return loader

    def load_dataset(self, name: str, **kwargs: Any) -> list[Any]:
        """调用 loader 加载样本，并统一转成 HarnessSample 列表。"""
        from .types import HarnessSample

        spec = self._datasets.get(name)
        if spec is None:
            raise KeyError(
                f"未注册的数据集：{name}；可用数据集：{', '.join(sorted(self._datasets)) or '无'}"
            )
        raw = spec.loader(**kwargs) or []
        samples: list[HarnessSample] = []
        for item in raw:
            if isinstance(item, HarnessSample):
                samples.append(item)
            elif isinstance(item, dict):
                samples.append(HarnessSample.from_dict(item))
            else:
                raise TypeError(f"数据集 {name} 返回了非法样本类型：{type(item).__name__}")
        return samples

    def datasets(self) -> dict[str, dict[str, str]]:
        return {
            n: {"name": s.name, "description": s.description}
            for n, s in self._datasets.items()
        }


# 模块级单例：全项目共享同一注册表
registry = Registry()
