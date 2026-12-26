# 可观测性（Observability）

为智衡 KnowledgeCore 的 AI 服务（`meter-kb-platform/ai-service`）提供生产级监控能力：
**Prometheus 指标** + **OpenTelemetry 链路追踪**。全部为新增能力，不改动现有业务逻辑，
依赖缺失时自动降级为 no-op，服务照常启动。

- 指标定义与埋点：`meter_kb/observability.py`
- 暴露端点：`meter-kb-platform/ai-service/routers/metrics.py`
- 埋点位置：`meter_kb/retriever.py`（检索）、`meter_kb/tools.py`（工具）、
  `meter_kb/token_meter/record.py`（LLM 调用）、`meter_kb/loop_guard.py`（死循环告警）、
  `meter-kb-platform/ai-service/services/rag_direct.py`（首 token 延迟 TTFT）

## 1. 指标清单

| 指标名 | 类型 | 标签 | 说明 |
| --- | --- | --- | --- |
| `kb_retrieval_latency_ms` | Histogram | `mode` | 检索耗时（毫秒，按 fast/deep 分） |
| `kb_retrieval_chunks` | Histogram | - | 单次检索返回的块数 |
| `kb_llm_calls_total` | Counter | `model` | LLM 调用次数（按模型分） |
| `kb_llm_latency_ms` | Histogram | `model` | LLM 调用耗时（毫秒，按模型分） |
| `kb_ttft_ms` | Histogram | `model` | 首 token 延迟（毫秒），定位「模型慢」还是「检索慢」 |
| `kb_tool_calls_total` | Counter | `tool` | 工具调用次数（按工具名分） |
| `kb_tool_failures_total` | Counter | `tool`,`reason` | 工具调用失败次数 |
| `kb_tokens_total` | Counter | `model`,`kind` | token 消耗量（kind=total/prompt/completion） |
| `kb_requests_total` | Counter | `path`,`status` | HTTP 请求总数（status=ok/error） |
| `kb_documents_total` | Gauge | - | 知识库已入库文档数 |

> Histogram 会额外暴露 `_bucket` / `_count` / `_sum`；Counter 会额外暴露 `_created`。

## 2. 端点

```bash
# Prometheus 文本格式（供抓取）
curl http://localhost:8001/metrics

# 关键指标 JSON 汇总（供页面 / 排查）
curl http://localhost:8001/metrics/summary
```

`/metrics/summary` 返回结构示例：

```json
{
  "available": true,
  "families": {
    "kb_requests": {"type": "counter", "samples": [{"name": "kb_requests_total", "labels": {"path": "/health", "status": "ok"}, "value": 1.0}]},
    "kb_documents_total": {"type": "gauge", "samples": [{"name": "kb_documents_total", "labels": {}, "value": 7.0}]}
  }
}
```

## 3. 接入 Prometheus

在 Prometheus 的 `prometheus.yml` 中增加抓取配置（AI 服务默认监听 `8001`）：

```yaml
scrape_configs:
  - job_name: meter-kb-ai-service
    metrics_path: /metrics
    scrape_interval: 15s
    static_configs:
      - targets: ["host.docker.internal:8001"]   # 宿主机运行 Prometheus 时
        # - targets: ["ai-service:8001"]         # Prometheus 与 ai-service 同一 docker 网络时
        labels:
          service: meter-kb-ai-service
```

常用查询示例：

```promql
# 检索 P95 延迟（按模式）
histogram_quantile(0.95, sum by (le, mode) (rate(kb_retrieval_latency_ms_bucket[5m])))

# LLM 调用 QPS（按模型）
sum by (model) (rate(kb_llm_calls_total[5m]))

# 工具失败率
sum by (tool) (rate(kb_tool_failures_total[5m]))
/ sum by (tool) (rate(kb_tool_calls_total[5m]))

# 请求错误率
sum(rate(kb_requests_total{status="error"}[5m])) / sum(rate(kb_requests_total[5m]))

# 知识库文档数
kb_documents_total
```

## 4. 接入 Jaeger / Tempo（链路追踪）

`meter_kb/observability.py` 提供 `setup_tracing(service_name)` 与 `get_tracer(name)`：

- **默认不导出**：仅本地 span（控制台），不依赖任何外部 collector；
- 设置环境变量 `OTEL_EXPORTER_OTLP_ENDPOINT` 后，自动启用 OTLP/gRPC 批量导出。

在 `docker-compose.yml` 的 `ai-service` 服务中增加环境变量即可：

```yaml
services:
  ai-service:
    environment:
      # OTLP/gRPC，Jaeger 4317 或 Tempo 4317
      OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4317
```

业务代码中创建 span：

```python
from meter_kb.observability import get_tracer

tracer = get_tracer("meter_kb.retriever")

with tracer.start_as_current_span("retrieve") as span:
    span.set_attribute("kb.mode", mode)
    nodes = retriever.retrieve(query)
```

Jaeger / Tempo 最小依赖（追加到 `docker-compose.yml`）：

```yaml
  jaeger:
    image: hub.rat.dev/jaegertracing/all-in-one:1.62
    ports:
      - "16686:16686"   # UI
      - "4317:4317"     # OTLP/gRPC
```

Tempo 同理，把 `OTEL_EXPORTER_OTLP_ENDPOINT` 指向 Tempo 的 4317 端口即可。

## 5. 降级与依赖

- `prometheus_client`、`opentelemetry-*` 均为**软依赖**，在 `requirements.txt` 中声明；
- 未安装时：`observe_*` 全部 no-op，`get_metrics()` 返回 `None`，
  `/metrics` 返回降级说明文本，服务不受影响；
- 依赖在首次使用时才导入（延迟导入），导入 `meter_kb.observability` 本身不会触发重依赖加载。