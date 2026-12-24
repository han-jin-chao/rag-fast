"""可观测性路由：Prometheus 指标暴露 + JSON 汇总。

  GET /api/metrics           Prometheus 文本格式（供 Prometheus 抓取）
  GET /api/metrics/summary   JSON 汇总（便于人工排查 / 前端展示）

指标由 ecom_kb.observability 统一注册；prometheus_client 缺失时自动降级 no-op。
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

from ecom_kb.observability import get_metrics, metrics_summary, refresh_catalog_gauges

router = APIRouter(prefix="/api/metrics", tags=["metrics"])

_PROM_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


@router.get("")
def prometheus_metrics() -> Response:
    """Prometheus 抓取端点：返回标准文本格式指标。"""
    refresh_catalog_gauges()
    return Response(content=get_metrics(), media_type=_PROM_CONTENT_TYPE)


@router.get("/summary")
def metrics_summary_endpoint() -> JSONResponse:
    """JSON 汇总端点：返回结构化指标快照。"""
    refresh_catalog_gauges()
    return JSONResponse(content=metrics_summary())