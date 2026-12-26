"""配额降级的上下文开关：超额时把本轮所有 LLM 调用切到轻量模型。

为什么用 contextvar 而不是改配置：
  · 降级是「这一次请求」的行为，不能改全局配置（否则所有用户一起降）；
  · contextvar 在 async 任务与线程池之间能正确传递（FastAPI 的 sync 路由会开线程），
    比 threading.local 更适合本项目的调用形态。
"""

from __future__ import annotations

import contextvars

__all__ = ["is_degraded", "set_degraded", "reset_degraded"]

_DEGRADED: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "quota_degraded", default=False
)


def is_degraded() -> bool:
    """当前上下文是否处于「配额超额降级」状态。"""
    return bool(_DEGRADED.get())


def set_degraded(flag: bool = True):
    """设置降级状态，返回 token 供 :func:`reset_degraded` 还原。"""
    return _DEGRADED.set(bool(flag))


def reset_degraded(token) -> None:
    """还原到设置前的状态。"""
    try:
        _DEGRADED.reset(token)
    except (ValueError, RuntimeError):  # pragma: no cover 不同上下文还原时忽略
        pass
