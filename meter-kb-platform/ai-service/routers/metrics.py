"""可观测性路由：Prometheus 指标暴露 + JSON 汇总。

  GET /metrics           Prometheus 文本格式（供 Prometheus 抓取）
  GET /metrics/summary   关键指标当前值 JSON 汇总（供页面 / 排查）

指标定义与埋点见 meter_kb/observability.py；prometheus_client 未安装时
/metrics 返回降级说明文本，服务不受影响。
"""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from meter_kb import observability

router = APIRouter(prefix="/metrics", tags=["可观测性"])


@router.get("", summary="Prometheus 指标（文本格式）")
def prometheus_metrics():
    return PlainTextResponse(
        observability.render_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@router.get("/", include_in_schema=False)
def prometheus_metrics_slash():
    return prometheus_metrics()


@router.get("/summary", summary="关键指标 JSON 汇总")
def metrics_summary():
    # 尽力刷新文档数 Gauge（失败不影响汇总返回）
    try:
        from meter_kb.index import get_indexed_file_names

        observability.observe_document_count(len(get_indexed_file_names()))
    except Exception:  # noqa: BLE001 索引未就绪时不阻断汇总
        pass
    return observability.metrics_summary()