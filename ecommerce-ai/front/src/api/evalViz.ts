// 评测可视化看板 API：走 /ai 代理到 AI 服务（端口 8002，路由带 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到 AI 服务根路径 */
const ai = axios.create({ baseURL: '/ai', timeout: 30000 });

/** 逐用例指标 */
export interface RunMetricsCase {
  id: string;
  group: string;
  recallAtK: number | null;
  hitAtK: number | null;
  mrr: number | null;
  precisionAtK: number | null;
  rougeL: number | null;
  bleu: number | null;
  passed: boolean;
}

/** 分组统计 */
export interface RunMetricsGroup {
  group: string;
  total: number | null;
  passRate: number | null;
  avgRecall: number | null;
}

/** 趋势点 */
export interface RunMetricsTrend {
  runId: string;
  createdAt: string;
  passRate: number | null;
  recallAtK: number | null;
  mrr: number | null;
}

/** 单次评测的图表友好指标聚合 */
export interface RunMetrics {
  runId: string;
  createdAt: string;
  summary: {
    passRate: number | null;
    total: number | null;
    passed: number | null;
    avg: Record<string, number | null>;
  };
  groups: RunMetricsGroup[];
  cases: RunMetricsCase[];
  trend: RunMetricsTrend[];
}

/** 评测历史简要信息（用于看板选择 run） */
export interface EvalRunBrief {
  runId: string;
  datasetId?: string;
  mode?: string;
  k?: number;
  caseCount?: number | null;
  passRate?: number | null;
  metrics?: Record<string, number | null>;
  durationSec?: number | null;
  file?: string;
}

/** 获取单次评测的图表友好指标聚合 */
export function getRunMetrics(runId: string): Promise<RunMetrics> {
  return ai
    .get<RunMetrics>(`/api/eval/runs/${encodeURIComponent(runId)}/metrics`)
    .then((r) => r.data);
}

/** 列出评测历史（供看板选择 run） */
export function listRuns(): Promise<EvalRunBrief[]> {
  return ai
    .get<{ count: number; runs: EvalRunBrief[] }>('/api/eval/runs')
    .then((r) => r.data?.runs ?? []);
}

export default { getRunMetrics, listRuns };