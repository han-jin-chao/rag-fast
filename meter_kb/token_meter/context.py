"""调用上下文：把「谁、哪个场景、哪个会话」透传到 LLM 埋点。

用 contextvars 而非全局变量：asyncio 任务与 LangGraph 流式分支都能继承，
且不同请求之间互不污染。线程池里默认不传播，取不到时回落为 anonymous。
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace


@dataclass
class CallContext:
    user_id: str = "anonymous"
    username: str = ""
    role: str = "USER"
    department: str = ""
    scene: str = ""  # chat / compact / skill / bid_review / vision / eval / ragas
    mode: str = ""  # fast / deep
    thread_id: str = ""
    run_id: str = ""
    extra: dict = field(default_factory=dict)


_current: ContextVar[CallContext] = ContextVar("token_meter_ctx", default=CallContext())


def current() -> CallContext:
    return _current.get()


@contextmanager
def call_context(**kwargs):
    """临时设置调用上下文（with 块内有效）。

    注意：流式响应 / 线程池切换后，__exit__ 可能运行在与 __enter__ 不同的
    Context，此时 ContextVar.reset(token) 会抛 ValueError。这里做兜底，
    避免计量埋点异常把正常回答打断。
    """
    token = _current.set(replace(_current.get(), **kwargs))
    try:
        yield
    finally:
        try:
            _current.reset(token)
        except ValueError:
            # 跨 Context 无法回滚：把当前 Context 的取值恢复为默认，避免上下文串用
            _current.set(CallContext())


def set_context(**kwargs) -> None:
    _current.set(replace(_current.get(), **kwargs))
