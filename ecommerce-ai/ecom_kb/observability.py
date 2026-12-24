"""可观测性（Observability）：Prometheus 指标 + OpenTelemetry 追踪。

设计原则：
  · 依赖延迟导入：prometheus_client / opentelemetry 均为可选依赖，
    首次使用时才 import；缺失时自动降级为 no-op，绝不因监控缺失而影响业务；
  · 指标集中在本模块，业务侧只调用 observe_* 便捷函数（1 行埋点）；
  · 追踪通过 setup_tracing() / get_tracer() 暴露，未配置 OTLP 端点时仅本地 no-op。

指标清单（前缀 ecom_）：
  ecom_retrieval_latency_seconds   检索延迟（Histogram，label: mode）
  ecom_retrieval_chunks            检索块数（Histogram，label: mode）
  ecom_llm_calls_total             LLM 调用次数（Counter，label: model）
  ecom_llm_latency_seconds         LLM 调用延迟（Histogram，label: model）
  ecom_tool_calls_total            工具调用次数（Counter，label: tool）
  ecom_tool_failures_total         工具调用失败数（Counter，label: tool）
  ecom_tokens_total                token 消耗（Counter，label: model,kind）
  ecom_http_requests_total         请求总数（Counter，label: path,status）
  ecom_http_errors_total           请求错误数（Counter，label: path,status）
  ecom_products_total              商品数（Gauge）
  ecom_materials_total             素材数（Gauge）
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from functools import wraps

# --------------------------------------------------------------------------- #
# 模块级状态（延迟初始化）
# --------------------------------------------------------------------------- #
_METRICS: dict | None = None      # 指标对象字典；None=未初始化，{}=不可用(no-op)
_REGISTRY = None                  # prometheus CollectorRegistry
_PROM_READY = False               # prometheus_client 是否可用
_TRACER_PROVIDER = None           # OpenTelemetry TracerProvider（未启用为 None）
_START_TS = time.time()           # 进程启动时间（用于 uptime）

# 检索延迟分桶（秒）与检索块数分桶
_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_CHUNK_BUCKETS = (1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 100)


# --------------------------------------------------------------------------- #
# 初始化（延迟导入，缺失降级 no-op）
# --------------------------------------------------------------------------- #
def _init_prometheus() -> None:
    """首次调用时导入 prometheus_client 并构建指标；失败则标记 no-op。"""
    global _METRICS, _REGISTRY, _PROM_READY
    if _METRICS is not None:
        return
    try:
        from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

        _REGISTRY = CollectorRegistry()
        _METRICS = {
            "retrieval_latency": Histogram(
                "ecom_retrieval_latency_seconds", "检索延迟（秒）", ["mode"],
                registry=_REGISTRY, buckets=_LATENCY_BUCKETS,
            ),
            "retrieval_chunks": Histogram(
                "ecom_retrieval_chunks", "单次检索返回块数", ["mode"],
                registry=_REGISTRY, buckets=_CHUNK_BUCKETS,
            ),
            "llm_calls": Counter(
                "ecom_llm_calls_total", "LLM 调用次数", ["model"], registry=_REGISTRY
            ),
            "llm_latency": Histogram(
                "ecom_llm_latency_seconds", "LLM 调用延迟（秒）", ["model"],
                registry=_REGISTRY, buckets=_LATENCY_BUCKETS,
            ),
            "tool_calls": Counter(
                "ecom_tool_calls_total", "工具调用次数", ["tool"], registry=_REGISTRY
            ),
            "tool_failures": Counter(
                "ecom_tool_failures_total", "工具调用失败数", ["tool"], registry=_REGISTRY
            ),
            "tokens": Counter(
                "ecom_tokens_total", "token 消耗", ["model", "kind"], registry=_REGISTRY
            ),
            "http_requests": Counter(
                "ecom_http_requests_total", "HTTP 请求总数", ["path", "status"],
                registry=_REGISTRY,
            ),
            "http_errors": Counter(
                "ecom_http_errors_total", "HTTP 请求错误数", ["path", "status"],
                registry=_REGISTRY,
            ),
            "products": Gauge(
                "ecom_products_total", "商品数量", registry=_REGISTRY
            ),
            "materials": Gauge(
                "ecom_materials_total", "素材数量", registry=_REGISTRY
            ),
        }
        _PROM_READY = True
    except Exception:  # noqa: BLE001 依赖缺失 / 初始化失败 → no-op
        _METRICS = {}
        _PROM_READY = False


def _m() -> dict:
    """返回指标字典（触发延迟初始化）；不可用时为空字典。"""
    if _METRICS is None:
        _init_prometheus()
    return _METRICS or {}


# --------------------------------------------------------------------------- #
# observe_* 便捷函数（业务侧 1 行埋点）
# --------------------------------------------------------------------------- #
def observe_retrieval(mode: str, latency_seconds: float, chunks: int) -> None:
    """记录一次检索：延迟 + 返回块数（按 mode）。"""
    m = _m()
    if not m:
        return
    m["retrieval_latency"].labels(mode=str(mode)).observe(latency_seconds)
    m["retrieval_chunks"].labels(mode=str(mode)).observe(chunks)


def observe_llm_call(model: str, latency_seconds: float,
                     prompt_tokens: int = 0, completion_tokens: int = 0) -> None:
    """记录一次 LLM 调用：次数 + 延迟 + token 消耗（按 model）。"""
    m = _m()
    if not m:
        return
    model = str(model)
    m["llm_calls"].labels(model=model).inc()
    m["llm_latency"].labels(model=model).observe(latency_seconds)
    if prompt_tokens:
        m["tokens"].labels(model=model, kind="prompt").inc(prompt_tokens)
    if completion_tokens:
        m["tokens"].labels(model=model, kind="completion").inc(completion_tokens)
    if prompt_tokens or completion_tokens:
        m["tokens"].labels(model=model, kind="total").inc(
            prompt_tokens + completion_tokens
        )


def observe_tool_call(tool: str, latency_seconds: float = 0.0) -> None:
    """记录一次工具调用成功（按 tool）。"""
    m = _m()
    if not m:
        return
    m["tool_calls"].labels(tool=str(tool)).inc()


def observe_tool_failure(tool: str) -> None:
    """记录一次工具调用失败（按 tool）。"""
    m = _m()
    if not m:
        return
    m["tool_failures"].labels(tool=str(tool)).inc()


def observe_http_request(path: str, status: int | str, latency_seconds: float = 0.0) -> None:
    """记录一次 HTTP 请求：总数 + 错误数（按 path/status，>=400 记为错误）。"""
    m = _m()
    if not m:
        return
    path = str(path)
    status = str(status)
    m["http_requests"].labels(path=path, status=status).inc()
    try:
        if int(status) >= 400:
            m["http_errors"].labels(path=path, status=status).inc()
    except (TypeError, ValueError):
        pass


def observe_catalog(products: int | None = None, materials: int | None = None) -> None:
    """刷新商品数 / 素材数 Gauge。"""
    m = _m()
    if not m:
        return
    if products is not None:
        m["products"].set(products)
    if materials is not None:
        m["materials"].set(materials)


# --------------------------------------------------------------------------- #
# 工具装饰器（tools.py 用）
# --------------------------------------------------------------------------- #
def instrument_tool(name: str):
    """装饰器：为工具函数记录调用次数 / 失败数 / 延迟，不改变原函数逻辑。"""

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
            except Exception:
                observe_tool_failure(name)
                raise
            observe_tool_call(name, time.perf_counter() - start)
            return result

        return wrapper

    return deco


# --------------------------------------------------------------------------- #
# LLM 回调（llm.py 用）：基于 LangChain CallbackHandler，不改模型类型
# --------------------------------------------------------------------------- #
def make_llm_callbacks(model: str) -> list:
    """返回挂到 ChatOpenAI 上的回调列表；langchain 不可用时返回空列表。"""
    try:
        from langchain_core.callbacks import BaseCallbackHandler
    except Exception:  # noqa: BLE001
        return []

    class _LLMMetricsHandler(BaseCallbackHandler):
        """on_llm_start/on_llm_end 记录次数、延迟与 token 消耗。"""

        def __init__(self) -> None:
            self._starts: dict = {}

        def on_llm_start(self, serialized, prompts, *, run_id=None, **kwargs) -> None:
            if run_id is not None:
                self._starts[run_id] = time.perf_counter()

        def on_llm_end(self, response, *, run_id=None, **kwargs) -> None:
            start = self._starts.pop(run_id, None) if run_id is not None else None
            latency = (time.perf_counter() - start) if start is not None else 0.0
            prompt_tokens = completion_tokens = 0
            llm_output = getattr(response, "llm_output", None) or {}
            usage = llm_output.get("token_usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)
            if not (prompt_tokens or completion_tokens):
                # 新版 LangChain：usage_metadata 挂在 message 上
                try:
                    msg = response.generations[0][0].message
                    meta = getattr(msg, "usage_metadata", None) or {}
                    prompt_tokens = int(meta.get("input_tokens") or 0)
                    completion_tokens = int(meta.get("output_tokens") or 0)
                except Exception:  # noqa: BLE001
                    pass
            observe_llm_call(model, latency, prompt_tokens, completion_tokens)

    return [_LLMMetricsHandler()]


# --------------------------------------------------------------------------- #
# Prometheus 输出
# --------------------------------------------------------------------------- #
def get_metrics() -> bytes:
    """返回 Prometheus 文本格式的指标（供 /api/metrics 使用）。"""
    _m()
    if not _PROM_READY:
        return b"# observability: prometheus_client not available (no-op)\n"
    from prometheus_client import generate_latest

    return generate_latest(_REGISTRY)


def metrics_summary() -> dict:
    """返回 JSON 可序列化的指标汇总（供 /api/metrics/summary 使用）。"""
    _m()
    if not _PROM_READY:
        return {
            "service": "ecommerce-ai",
            "prometheus_available": False,
            "message": "prometheus_client 未安装，指标为 no-op",
            "families": {},
        }
    families: dict = {}
    for key, metric in _METRICS.items():
        rows = []
        name = key
        for mo in metric.collect():
            name = mo.name
            for s in mo.samples:
                rows.append({"name": s.name, "labels": dict(s.labels), "value": s.value})
        families[name] = rows
    return {
        "service": "ecommerce-ai",
        "prometheus_available": True,
        "uptime_seconds": round(time.time() - _START_TS, 3),
        "families": families,
    }


def refresh_catalog_gauges() -> None:
    """从 products 数据源刷新商品数 / 素材数 Gauge（失败忽略）。"""
    try:
        from .products import MATERIALS, PRODUCTS

        observe_catalog(products=len(PRODUCTS), materials=len(MATERIALS))
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# OpenTelemetry 追踪
# --------------------------------------------------------------------------- #
def setup_tracing(service_name: str = "ecommerce-ai", endpoint: str | None = None):
    """初始化 TracerProvider；未安装 opentelemetry 或未配置端点时降级 no-op。

    返回 TracerProvider 实例，失败返回 None。
    """
    global _TRACER_PROVIDER
    if _TRACER_PROVIDER is not None:
        return _TRACER_PROVIDER
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider

        provider = TracerProvider(
            resource=Resource.create({SERVICE_NAME: service_name})
        )
        endpoint = endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )
                from opentelemetry.sdk.trace.export import BatchSpanProcessor

                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint))
                )
            except Exception:  # noqa: BLE001 导出器缺失则仅本地采样
                pass
        trace.set_tracer_provider(provider)
        _TRACER_PROVIDER = provider
        return provider
    except Exception:  # noqa: BLE001
        return None


class _NoopSpan:
    """no-op Span：支持上下文管理器与常用方法。"""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def set_attribute(self, *a, **k):
        return self

    def add_event(self, *a, **k):
        return None

    def set_status(self, *a, **k):
        return None


class _NoopTracer:
    """no-op Tracer：start_as_current_span 返回 no-op Span。"""

    def start_as_current_span(self, *a, **k):
        return _NoopSpan()

    def start_span(self, *a, **k):
        return _NoopSpan()


def get_tracer(name: str = "ecom_kb"):
    """获取 Tracer；未启用 tracing 时返回 no-op Tracer。"""
    if _TRACER_PROVIDER is None:
        return _NoopTracer()
    try:
        from opentelemetry import trace

        return trace.get_tracer(name)
    except Exception:  # noqa: BLE001
        return _NoopTracer()


@contextmanager
def trace_span(name: str, **attrs):
    """便捷上下文：`with trace_span('retrieve', mode='fast'):`。"""
    tracer = get_tracer()
    span = tracer.start_as_current_span(name)
    try:
        for k, v in attrs.items():
            try:
                span.set_attribute(k, v)
            except Exception:  # noqa: BLE001
                pass
        yield span
    finally:
        try:
            span.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# HTTP 中间件（纯 ASGI，兼容 SSE 流式响应）
# --------------------------------------------------------------------------- #
def install_metrics_middleware(app):
    """给 FastAPI/Starlette app 挂载请求计数中间件（按 path/status）。"""
    try:
        from starlette.types import ASGIApp, Message, Receive, Scope, Send  # noqa: F401
    except Exception:  # noqa: BLE001
        return app

    class _MetricsMiddleware:
        def __init__(self, app, **kwargs):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope.get("type") != "http":
                await self.app(scope, receive, send)
                return
            start = time.perf_counter()
            status = "500"

            async def _send(message):
                nonlocal status
                if message["type"] == "http.response.start":
                    status = str(message["status"])
                await send(message)

            try:
                await self.app(scope, receive, _send)
            finally:
                route = scope.get("route")
                path = getattr(route, "path", None) or "unmatched"
                observe_http_request(path, status, time.perf_counter() - start)

    app.add_middleware(_MetricsMiddleware)
    return app


__all__ = [
    "observe_retrieval",
    "observe_llm_call",
    "observe_tool_call",
    "observe_tool_failure",
    "observe_http_request",
    "observe_catalog",
    "instrument_tool",
    "make_llm_callbacks",
    "get_metrics",
    "metrics_summary",
    "refresh_catalog_gauges",
    "setup_tracing",
    "get_tracer",
    "trace_span",
    "install_metrics_middleware",
]