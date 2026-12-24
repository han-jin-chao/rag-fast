// AI 可观测性可视化：直接对接 AI 服务（端口 8001）的 Prometheus 指标汇总
// 与统一业务接口（/api 前缀 + code 包装）不同，这里走 /ai 代理，返回原始 JSON。
import axios from 'axios';

/** 单个 Prometheus 样本（已扁平化，便于前端直接遍历渲染） */
export interface MetricSample {
  name: string;
  type: string;
  value: number;
  labels: Record<string, string>;
}

/** TTFT（首 token 延迟）汇总 */
export interface TtftSummary {
  count: number;
  avg: number | null;
  p50: number | null;
  p95: number | null;
}

/** 请求错误率汇总 */
export interface RequestsSummary {
  total: number;
  errors: number;
  errorRate: number;
}

/** /metrics/summary 返回结构 */
export interface MetricsSummary {
  available: boolean;
  metrics: MetricSample[];
  ttft: TtftSummary;
  requests: RequestsSummary;
  uptimeSeconds: number;
  families?: Record<
    string,
    { type: string; samples: Array<{ name: string; labels: Record<string, string>; value: number }> }
  >;
  error?: string;
}

/** AI 服务专用 axios 实例：baseURL 指向 /ai 代理 */
const aiRequest = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

/** 拉取 AI 指标汇总（供看板每 5 秒轮询） */
export async function getMetricsSummary(): Promise<MetricsSummary> {
  const { data } = await aiRequest.get<MetricsSummary>('/metrics/summary');
  return data;
}

export default aiRequest;