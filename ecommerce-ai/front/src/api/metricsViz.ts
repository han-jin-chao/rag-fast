// AI 服务可观测性指标（Prometheus）可视化数据访问层
// 对应后端：service/routers/metrics.py  GET /api/metrics/summary
// 独立 axios 实例（baseURL=/ai），直接返回原始 JSON（非 {code,data} 业务包裹）
import axios from 'axios';

/** 扁平指标样本 */
export interface MetricSample {
  name: string;
  type: string;
  value: number;
  labels: Record<string, string>;
}

/** 直方图分桶（le 为 null 表示 +Inf） */
export interface HistogramBucket {
  le: number | null;
  leLabel?: string;
  count: number;
}

/** 单个 label 分组的直方图统计 */
export interface HistogramGroup {
  buckets: HistogramBucket[];
  count: number;
  sum: number;
  avg: number;
  p50: number;
  p95: number;
}

/** TTFT 总览 */
export interface TtftSummary {
  count: number;
  avg: number;
  p50: number;
  p95: number;
}

/** 请求统计 */
export interface RequestsSummary {
  total: number;
  errors: number;
  errorRate: number;
}

/** /api/metrics/summary 汇总结构 */
export interface MetricsSummary {
  service?: string;
  prometheusAvailable?: boolean;
  prometheus_available?: boolean;
  uptimeSeconds?: number;
  uptime_seconds?: number;
  families?: Record<string, unknown>;
  metrics?: MetricSample[];
  histograms?: Record<string, Record<string, HistogramGroup>>;
  ttft?: TtftSummary;
  requests?: RequestsSummary;
}

const metricsClient = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

/** 获取指标汇总（供看板画图） */
export function getMetricsSummary(): Promise<MetricsSummary> {
  return metricsClient.get<MetricsSummary>('/api/metrics/summary').then((r) => r.data);
}

export default metricsClient;