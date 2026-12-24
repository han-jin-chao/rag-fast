// 评测可视化看板 API：走 Vite/nginx 的 /ai 代理到 AI 服务（8001，路由无 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到后端 */
const ai = axios.create({ baseURL: '/ai', timeout: 30000 });

/** 逐用例指标 */
export interface RunMetricsCase {
  id: string;
  group: string;
  recallAtK: number | null;
  mrr: number | null;
  precisionAtK: number | null;
  rougeL: number | null;
  ndcgAtK: number | null;
  bleu: number | null;
  citationAccuracy: number | null;
  hallucinationRate: number | null;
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
export interface RagasRunBrief {
  id: string;
  dataset_id?: string;
  dataset_name?: string;
  mode?: string;
  k?: number;
  case_count?: number | null;
  pass_rate?: number | null;
  created_at?: string;
}

/** 获取单次评测的图表友好指标聚合 */
export function getRunMetrics(runId: string): Promise<RunMetrics> {
  return ai.get<RunMetrics>(`/eval/ragas/runs/${runId}/metrics`).then((r) => r.data);
}

/** 列出评测历史（按创建时间倒序，供看板选择 run） */
export function listRuns(limit = 50): Promise<RagasRunBrief[]> {
  return ai.get<RagasRunBrief[]>('/eval/ragas/runs', { params: { limit } }).then((r) => r.data);
}

export default { getRunMetrics, listRuns };