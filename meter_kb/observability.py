"""可观测性（Observability）：Prometheus 指标 + OpenTelemetry 链路追踪。

设计目标（生产级可观测性，且不引入硬性外部依赖）：
  1. 指标：检索 / LLM / 工具 / Token / 请求 / 文档规模，覆盖 AI 应用关键链路；
  2. 软依赖：prometheus_client、opentelemetry 均为「可选依赖」，
     未安装时本模块照常导入，所有 observe_* 退化为 no-op，get_metrics() 返回 None，
     服务仍可正常启动（降级不影响功能）；
  3. 延迟导入：prometheus_client / opentelemetry 在首次使用时才导入，
     避免导入本模块即触发重依赖加载；
  4. 追踪默认不导出：仅本地 span（控制台），设置 OTEL_EXPORTER_OTLP_ENDPOINT
     后才启用 OTLP 导出，避免强依赖外部 collector。

业务代码只调用 observe_* / get_tracer，不直接依赖 prometheus_client。
"""

from __future__ import annotations

import os
import time
from typing import Any

# prometheus_client 模块缓存：None=尚未加载，False=不可用（未安装）
_prom: Any = None
# 指标实例缓存（惰性构建，保证只注册一次，避免重复注册报错）
_metrics_cache: dict[str, Any] | None = None
# 进程启动时间戳（用于 /metrics/summary 上报 uptimeSeconds）
_START_TIME = time.time()


# ============================ Prometheus（软依赖，延迟导入） ============================
def _load_prom():
    """惰性导入 prometheus_client；未安装返回 None（调用方降级为 no-op）。"""
    global _prom
    if _prom is None:
        try:
            import prometheus_client as _p  # noqa: PLC0415

            _prom = _p
        except Exception:  # noqa: BLE001 未安装 / 导入失败都降级
            _prom = False
    return _prom or None


def _build_metrics(prom) -> dict[str, Any]:
    """定义全部指标（prometheus_client 可用时执行一次）。"""
    return {
        # 检索：延迟（按模式分）+ 返回块数
        "retrieval_latency": prom.Histogram(
            "kb_retrieval_latency_ms",
            "检索耗时（毫秒，按检索模式分）",
            labelnames=["mode"],
            buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000),
        ),
        "retrieval_chunks": prom.Histogram(
            "kb_retrieval_chunks",
            "单次检索返回的块数",
            buckets=(0, 1, 3, 5, 10, 20, 40, 80, 160, 320),
        ),
        # LLM：调用次数 / 延迟（按模型分）
        "llm_calls": prom.Counter(
            "kb_llm_calls_total",
            "LLM 调用次数（按模型分）",
            labelnames=["model"],
        ),
        "llm_latency": prom.Histogram(
            "kb_llm_latency_ms",
            "LLM 调用耗时（毫秒，按模型分）",
            labelnames=["model"],
            buckets=(50, 100, 250, 500, 1500, 3000, 8000, 20000, 60000),
        ),
        # TTFT：首 token 延迟（毫秒，按模型分）
        "ttft": prom.Histogram(
            "kb_ttft_ms",
            "首 token 延迟 TTFT（毫秒，按模型分）",
            labelnames=["model"],
            buckets=(50, 100, 250, 500, 1000, 2000, 5000, 10000, 20000, 60000),
        ),
        # 工具：调用次数 / 失败次数（按工具名分）
        "tool_calls": prom.Counter(
            "kb_tool_calls_total",
            "工具调用次数（按工具名分）",
            labelnames=["tool"],
        ),
        "tool_failures": prom.Counter(
            "kb_tool_failures_total",
            "工具调用失败次数（按工具名与原因分）",
            labelnames=["tool", "reason"],
        ),
        # Token 消耗（按模型 + 类型分）
        "tokens": prom.Counter(
            "kb_tokens_total",
            "token 消耗量（按模型与类型分）",
            labelnames=["model", "kind"],
        ),
        # 请求总数 / 错误数（按路径 + 状态分）
        "requests": prom.Counter(
            "kb_requests_total",
            "HTTP 请求总数（按路径与状态分）",
            labelnames=["path", "status"],
        ),
        # 知识库文档数
        "documents": prom.Gauge(
            "kb_documents_total",
            "知识库已入库文档数",
        ),
    }


def _metrics() -> dict[str, Any] | None:
    """惰性构建并返回指标字典；prometheus_client 不可用时返回 None。"""
    global _metrics_cache
    prom = _load_prom()
    if prom is None:
        return None
    if _metrics_cache is None:
        _metrics_cache = _build_metrics(prom)
    return _metrics_cache


# ============================ 便捷埋点函数（业务侧统一入口） ============================
def observe_retrieval(mode: str, latency_ms: float, chunks: int) -> None:
    """记录一次检索：耗时（按模式分）与返回块数。"""
    m = _metrics()
    if m is None:
        return
    try:
        m["retrieval_latency"].labels(mode=mode or "unknown").observe(float(latency_ms))
        m["retrieval_chunks"].observe(int(chunks))
    except Exception:  # noqa: BLE001 埋点异常绝不影响业务
        pass


def observe_llm(model: str, latency_ms: float | None = None, tokens: int = 0) -> None:
    """记录一次 LLM 调用：次数（按模型分）、耗时、token 消耗。"""
    m = _metrics()
    if m is None:
        return
    name = model or "unknown"
    try:
        m["llm_calls"].labels(model=name).inc()
        if latency_ms is not None:
            m["llm_latency"].labels(model=name).observe(float(latency_ms))
        if tokens:
            m["tokens"].labels(model=name, kind="total").inc(int(tokens))
    except Exception:  # noqa: BLE001
        pass


def observe_ttft(ms: float, model: str = "") -> None:
    """记录一次首 token 延迟（TTFT，按模型分）。"""
    m = _metrics()
    if m is None:
        return
    try:
        m["ttft"].labels(model=model or "unknown").observe(float(ms))
    except Exception:  # noqa: BLE001 埋点异常绝不影响业务
        pass


def observe_tool(
    name: str, ok: bool, latency_ms: float | None = None, reason: str = ""
) -> None:
    """记录一次工具调用：次数（按工具名分），失败时同时记失败计数。"""
    m = _metrics()
    if m is None:
        return
    tool = name or "unknown"
    try:
        m["tool_calls"].labels(tool=tool).inc()
        if not ok:
            m["tool_failures"].labels(tool=tool, reason=reason or "error").inc()
    except Exception:  # noqa: BLE001
        pass


def observe_tokens(model: str, tokens: int = 0, kind: str = "total") -> None:
    """单独记录 token 消耗（按模型 + 类型，如 prompt / completion / total）。"""
    if not tokens:
        return
    m = _metrics()
    if m is None:
        return
    try:
        m["tokens"].labels(model=model or "unknown", kind=kind).inc(int(tokens))
    except Exception:  # noqa: BLE001
        pass


def observe_request(path: str, status: str = "ok") -> None:
    """记录一次 HTTP 请求（按路径 + 状态 ok / error）。"""
    if not path:
        return
    m = _metrics()
    if m is None:
        return
    try:
        m["requests"].labels(path=path, status=status).inc()
    except Exception:  # noqa: BLE001
        pass


def observe_document_count(count: int) -> None:
    """设置知识库文档数 Gauge（当前值，非累加）。"""
    m = _metrics()
    if m is None:
        return
    try:
        m["documents"].set(int(count))
    except Exception:  # noqa: BLE001
        pass


# ============================ 对外读取接口 ============================
def get_metrics():
    """返回 prometheus_client 的 REGISTRY（供 /metrics 渲染）；未安装返回 None。"""
    _metrics()  # 确保指标已注册
    prom = _load_prom()
    return getattr(prom, "REGISTRY", None) if prom else None


def render_metrics() -> str:
    """渲染 Prometheus 文本格式（供 /metrics 端点）。"""
    prom = _load_prom()
    _metrics()
    if prom is None:
        return "# prometheus_client 未安装，可观测性指标不可用（服务降级运行）\n"
    try:
        return prom.generate_latest(prom.REGISTRY).decode("utf-8")
    except Exception as exc:  # noqa: BLE001
        return f"# 指标渲染失败：{exc}\n"


def _percentile_from_buckets(samples: list[dict[str, Any]], pct: float) -> float | None:
    """从 Prometheus Histogram 的 bucket 样本估算分位数（桶内线性插值）。

    samples 需包含 ``*_bucket``（labels 含 le）与 ``*_count`` 样本。
    """
    buckets: list[tuple[float, float]] = []
    total: float | None = None
    for s in samples:
        name = str(s.get("name", ""))
        labels = s.get("labels", {}) or {}
        try:
            value = float(s.get("value", 0))
        except (TypeError, ValueError):
            continue
        if name.endswith("_count"):
            total = value
            continue
        if not name.endswith("_bucket"):
            continue
        le = labels.get("le")
        if le is None:
            continue
        try:
            upper = float(le)
        except (TypeError, ValueError):
            # 跳过 +Inf 桶（总量已由 _count 提供）
            continue
        buckets.append((upper, value))
    if not buckets:
        return None
    buckets.sort(key=lambda x: x[0])
    if total is None:
        total = buckets[-1][1]
    if total <= 0:
        return None
    target = total * pct
    prev_upper = 0.0
    prev_count = 0.0
    for upper, count in buckets:
        if count >= target:
            width = upper - prev_upper
            in_bucket = count - prev_count
            if in_bucket <= 0:
                return upper
            frac = (target - prev_count) / in_bucket
            return round(prev_upper + width * frac, 1)
        prev_upper = upper
        prev_count = count
    return round(buckets[-1][0], 1)


def metrics_summary() -> dict[str, Any]:
    """汇总关键指标当前值（供 /metrics/summary JSON，结构面向前端直接画图）。

    返回结构::

        {
          "available": bool,
          "metrics": [{"name", "type", "value", "labels"}],   # 扁平样本数组
          "ttft": {"count", "avg", "p50", "p95"},
          "requests": {"total", "errors", "errorRate"},
          "uptimeSeconds": float,
          "families": {name: {"type", "samples": [...]}}      # 保留原结构
        }
    """
    prom = _load_prom()
    _metrics()
    summary: dict[str, Any] = {
        "available": prom is not None,
        "metrics": [],
        "ttft": {"count": 0, "avg": None, "p50": None, "p95": None},
        "requests": {"total": 0, "errors": 0, "errorRate": 0.0},
        "uptimeSeconds": round(time.time() - _START_TIME, 1),
        "families": {},
    }
    if prom is None or getattr(prom, "REGISTRY", None) is None:
        return summary
    families: dict[str, Any] = {}
    try:
        for metric in prom.REGISTRY.collect():
            if not metric.name.startswith("kb_"):
                continue
            families[metric.name] = {
                "type": metric.type,
                "samples": [
                    {"name": s.name, "labels": dict(s.labels), "value": s.value}
                    for s in metric.samples
                ],
            }
    except Exception as exc:  # noqa: BLE001
        summary["error"] = str(exc)
    summary["families"] = families

    # 扁平样本数组：便于前端直接遍历渲染
    metrics_list: list[dict[str, Any]] = []
    for fam in families.values():
        for s in fam["samples"]:
            metrics_list.append(
                {
                    "name": s["name"],
                    "type": fam["type"],
                    "value": s["value"],
                    "labels": s["labels"],
                }
            )
    summary["metrics"] = metrics_list

    # TTFT：计数 / 均值 / P50 / P95
    ttft_samples = families.get("kb_ttft_ms", {}).get("samples", [])
    ttft_count = 0.0
    ttft_sum = 0.0
    for s in ttft_samples:
        if s["name"] == "kb_ttft_ms_count":
            ttft_count = float(s["value"])
        elif s["name"] == "kb_ttft_ms_sum":
            ttft_sum = float(s["value"])
    summary["ttft"] = {
        "count": int(ttft_count),
        "avg": round(ttft_sum / ttft_count, 1) if ttft_count else None,
        "p50": _percentile_from_buckets(ttft_samples, 0.5),
        "p95": _percentile_from_buckets(ttft_samples, 0.95),
    }

    # 请求错误率：status=error 的占比
    req_samples = families.get("kb_requests_total", {}).get("samples", [])
    req_total = sum(float(s["value"]) for s in req_samples)
    req_errors = sum(
        float(s["value"]) for s in req_samples if s["labels"].get("status") == "error"
    )
    summary["requests"] = {
        "total": int(req_total),
        "errors": int(req_errors),
        "errorRate": round(req_errors / req_total, 4) if req_total else 0.0,
    }
    return summary


# ============================ HTTP 请求埋点中间件（纯 ASGI，兼容 SSE） ============================
class PrometheusMiddleware:
    """统计 HTTP 请求总数 / 错误数。

    纯 ASGI 实现（不缓冲响应体），对 StreamingResponse / SSE 流式输出无副作用。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        status = "ok"

        async def _send(message):
            nonlocal status
            if message.get("type") == "http.response.start":
                code = int(message.get("status", 200))
                status = "error" if code >= 400 else "ok"
            await send(message)

        try:
            await self.app(scope, receive, _send)
        except Exception:
            observe_request(path, "error")
            raise
        observe_request(path, status)


# ============================ OpenTelemetry 链路追踪（软依赖，默认不导出） ============================
_tracing_initialized = False


class _NoopSpan:
    """opentelemetry 未安装时的空 span（支持 with 语法，所有方法 no-op）。"""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def set_attribute(self, *args, **kwargs):
        return None

    def add_event(self, *args, **kwargs):
        return None

    def set_status(self, *args, **kwargs):
        return None

    def record_exception(self, *args, **kwargs):
        return None

    def end(self, *args, **kwargs):
        return None

    def is_recording(self) -> bool:
        return False


class _NoopTracer:
    """opentelemetry 未安装时的空 tracer。"""

    def start_span(self, name: str = "", **kwargs):
        return _NoopSpan()

    def start_as_current_span(self, name: str = "", **kwargs):
        return _NoopSpan()


def setup_tracing(service_name: str = "meter-kb-ai-service") -> bool:
    """配置 TracerProvider（幂等）。

    默认仅本地 span（SimpleSpanProcessor → 控制台），不依赖外部 collector；
    设置环境变量 OTEL_EXPORTER_OTLP_ENDPOINT（如 http://localhost:4317）后，
    自动启用 OTLP/gRPC 批量导出到 Jaeger / Tempo / OTel Collector。
    返回是否成功启用（opentelemetry 未安装时返回 False，服务不受影响）。
    """
    global _tracing_initialized
    if _tracing_initialized:
        return True
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
            SimpleSpanProcessor,
        )
    except Exception:  # noqa: BLE001 未安装时静默降级
        _tracing_initialized = True
        return False

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
            print(f"  [Tracing] OTLP 导出已启用：{endpoint}", flush=True)
        except Exception as exc:  # noqa: BLE001 导出器缺失时回退本地
            print(f"  [Tracing] OTLP 导出器不可用（{exc}），回退本地控制台", flush=True)
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    else:
        # 默认不导出，仅本地 span（控制台），避免依赖外部 collector
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    _tracing_initialized = True
    return True


def get_tracer(name: str = "meter_kb"):
    """获取 tracer；opentelemetry 未安装时返回 no-op tracer（不报错）。"""
    try:
        from opentelemetry import trace
    except Exception:  # noqa: BLE001
        return _NoopTracer()
    return trace.get_tracer(name)


__all__ = [
    "PrometheusMiddleware",
    "get_metrics",
    "get_tracer",
    "metrics_summary",
    "observe_document_count",
    "observe_llm",
    "observe_request",
    "observe_retrieval",
    "observe_tokens",
    "observe_tool",
    "observe_ttft",
    "render_metrics",
    "setup_tracing",
]