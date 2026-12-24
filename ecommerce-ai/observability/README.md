# 可观测性（Observability）

项目B（ecommerce-ai）的生产级监控方案：**Prometheus 指标 + OpenTelemetry 追踪**。
所有依赖均为**可选**，缺失时自动降级 no-op，不影响业务逻辑。

- 指标定义与埋点：`ecom_kb/observability.py`
- 暴露端点：`service/routers/metrics.py`
- 埋点位置：`ecom_kb/retriever.py`（检索）、`ecom_kb/tools.py`（工具）、`ecom_kb/llm.py`（LLM）

---

## 1. 指标清单（前缀 `ecom_`）

| 指标名 | 类型 | 标签 | 说明 |
| --- | --- | --- | --- |
| `ecom_retrieval_latency_seconds` | Histogram | `mode` | 检索延迟（秒），按 fast/deep |
| `ecom_retrieval_chunks` | Histogram | `mode` | 单次检索返回块数 |
| `ecom_llm_calls_total` | Counter | `model` | LLM 调用次数 |
| `ecom_llm_latency_seconds` | Histogram | `model` | LLM 调用延迟（秒） |
| `ecom_tool_calls_total` | Counter | `tool` | 工具调用次数 |
| `ecom_tool_failures_total` | Counter | `tool` | 工具调用失败数 |
| `ecom_tokens_total` | Counter | `model`, `kind` | token 消耗，`kind` ∈ prompt/completion/total |
| `ecom_http_requests_total` | Counter | `path`, `status` | HTTP 请求总数（path 为路由模板） |
| `ecom_http_errors_total` | Counter | `path`, `status` | HTTP 请求错误数（status ≥ 400） |
| `ecom_products_total` | Gauge | — | 商品数量（每次抓取刷新） |
| `ecom_materials_total` | Gauge | — | 素材数量（每次抓取刷新） |

---

## 2. 端点用法

服务端口 `8002`（容器 `ecom-ai-service`）。

```bash
# Prometheus 文本格式（供抓取）
curl http://localhost:8002/api/metrics

# JSON 汇总（人工排查 / 前端展示）
curl http://localhost:8002/api/metrics/summary
```

`/api/metrics` 返回标准 Prometheus  exposition 格式；`/api/metrics/summary` 返回
`{"service", "prometheus_available", "uptime_seconds", "families": {...}}`。

---

## 3. Prometheus 抓取配置示例

`prometheus.yml`：

```yaml
global:
  scrape_interval: 15s
  evaluation_interval: 15s

scrape_configs:
  - job_name: ecom-ai
    static_configs:
      - targets: ["host.docker.internal:8002"]   # 宿主机运行 Prometheus 时
        # targets: ["ecom-ai:8002"]              # Prometheus 与 AI 服务同 Docker 网络时
        labels:
          service: ecommerce-ai
          env: prod
```

常用查询示例：

```promql
# 检索 P95 延迟（按模式）
histogram_quantile(0.95, sum by (le, mode) (rate(ecom_retrieval_latency_seconds_bucket[5m])))

# LLM 调用 QPS（按模型）
sum by (model) (rate(ecom_llm_calls_total[1m]))

# 工具失败率
sum by (tool) (rate(ecom_tool_failures_total[5m]))
  / sum by (tool) (rate(ecom_tool_calls_total[5m]))

# HTTP 5xx 错误率
sum(rate(ecom_http_errors_total[5m])) / sum(rate(ecom_http_requests_total[5m]))
```

---

## 4. Jaeger / Tempo 接入

`ecom_kb.observability.setup_tracing()` 在服务启动（`service/main.py` 的 lifespan）时调用。
配置环境变量即可把 span 导出到 OTLP 兼容后端（Jaeger / Tempo / Grafana）：

```bash
# 方式一：OTLP HTTP（推荐，Jaeger 4318 / Tempo 4318）
export OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318
# 方式二：在 docker-compose 的 ecom-ai environment 中追加
#   OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318
```

- 未设置 `OTEL_EXPORTER_OTLP_ENDPOINT` 时，仅创建本地 TracerProvider，不发起网络导出；
- 未安装 `opentelemetry-*` 依赖时，`get_tracer()` 返回 no-op Tracer，业务无感；
- 代码内手动埋点：`from ecom_kb.observability import get_tracer, trace_span`
  ```python
  with trace_span("retrieve", mode="fast"):
      ...
  ```

Jaeger 最小 docker-compose 片段：

```yaml
  jaeger:
    image: jaegertracing/all-in-one:1.57
    ports:
      - "16686:16686"   # UI
      - "4318:4318"     # OTLP HTTP
```

Tempo 接入：将 `OTEL_EXPORTER_OTLP_ENDPOINT` 指向 Tempo 的 OTLP HTTP 端口（默认 `4318`），
并在 Tempo 配置中启用 `otlp` receiver 即可。

---

## 5. 降级说明

| 缺失依赖 | 行为 |
| --- | --- |
| `prometheus_client` | 所有 `observe_*` 为 no-op；`/api/metrics` 返回注释文本，`/summary` 返回 `prometheus_available=false` |
| `opentelemetry-*` | `setup_tracing()` 返回 `None`；`get_tracer()` 返回 no-op Tracer |
| `langchain_core` | LLM 回调为空列表，不影响模型构造 |