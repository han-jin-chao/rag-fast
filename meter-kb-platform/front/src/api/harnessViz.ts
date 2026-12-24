// 评测 Harness API：走 Vite/nginx 的 /ai 代理到 AI 服务（8001，路由无 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到后端 */
const harnessClient = axios.create({ baseURL: '/ai', timeout: 30000 });

// 携带登录态 + 内部令牌（AI_INTERNAL_TOKEN 非空时后端要求 X-Internal-Token）
harnessClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  const internalToken =
    localStorage.getItem('aiInternalToken') || localStorage.getItem('internalToken');
  if (internalToken) {
    config.headers['X-Internal-Token'] = internalToken;
  }
  return config;
});

/** 注册目录条目（指标 / 目标 / 数据集） */
export interface HarnessCatalogItem {
  name: string;
  description?: string;
}

/** POST /harness/run 请求体 */
export interface HarnessRunRequest {
  name?: string;
  target: string;
  dataset: string;
  metrics?: string[];
  concurrency?: number;
  targetKwargs?: Record<string, unknown>;
  datasetKwargs?: Record<string, unknown>;
}

/** 已保存实验摘要 */
export interface HarnessRunSummary {
  experimentId: string;
  name?: string | null;
  target?: string | null;
  dataset?: string | null;
  metrics?: string[];
  startedAt?: string | null;
  durationMs?: number | null;
}

/** 归一化后的实验详情 */
export interface HarnessRunDetail extends HarnessRunSummary {
  metricValues: Record<string, number | null>;
  samples: HarnessSampleRow[];
  raw?: Record<string, unknown>;
}

/** 归一化后的逐样本行 */
export interface HarnessSampleRow {
  id: string;
  question: string;
  group: string;
  metrics: Record<string, number | null>;
}

/** 多实验对比结果 */
export interface HarnessCompareResult {
  experiments: HarnessRunSummary[];
  metrics: { name: string; values: Record<string, number | null> }[];
}

/** 回归门禁结果 */
export interface HarnessGateResult {
  runId?: string;
  baselineId?: string;
  rules?: unknown;
  passed?: boolean;
  [key: string]: unknown;
}

type AnyRec = Record<string, any>;

const RESERVED_SAMPLE_KEYS = new Set([
  'id',
  'sampleId',
  'sample_id',
  'caseId',
  'case_id',
  'question',
  'query',
  'input',
  'prompt',
  'text',
  'group',
  'groupName',
  'group_name',
  'tag',
  'metrics',
  'scores',
  'values',
  'metric_values',
  'metricValues',
]);

/** 转数值：布尔/数字/数字字符串，其余返回 null */
function pickNumber(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'boolean') return v ? 1 : 0;
  if (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v))) return Number(v);
  return null;
}

/** 指标值提取：兼容 {name, value} 列表与 name -> value/对象 映射 */
export function toMetricMap(raw: unknown): Record<string, number | null> {
  const out: Record<string, number | null> = {};
  if (!raw) return out;
  if (Array.isArray(raw)) {
    raw.forEach((item) => {
      if (typeof item === 'string') {
        out[item] = null;
        return;
      }
      if (item && typeof item === 'object') {
        const rec = item as AnyRec;
        const name = rec.name ?? rec.metric ?? rec.key;
        if (name != null) {
          out[String(name)] = pickNumber(
            rec.value ?? rec.score ?? rec.mean ?? rec.avg ?? rec.result,
          );
        }
      }
    });
    return out;
  }
  if (typeof raw === 'object') {
    Object.entries(raw as AnyRec).forEach(([k, v]) => {
      if (v && typeof v === 'object' && !Array.isArray(v)) {
        const rec = v as AnyRec;
        out[k] = pickNumber(rec.value ?? rec.score ?? rec.mean ?? rec.avg ?? rec.result);
      } else {
        out[k] = pickNumber(v);
      }
    });
  }
  return out;
}

/** 归一化逐样本行 */
function normalizeSample(item: AnyRec, index: number): HarnessSampleRow {
  const id = item.id ?? item.sampleId ?? item.sample_id ?? item.caseId ?? item.case_id ?? `#${index + 1}`;
  const question = item.question ?? item.query ?? item.input ?? item.prompt ?? item.text ?? '';
  const group = item.group ?? item.groupName ?? item.group_name ?? item.tag ?? '';
  const nested = item.metrics ?? item.scores ?? item.values ?? item.metric_values ?? item.metricValues;
  let metrics: Record<string, number | null>;
  if (nested && typeof nested === 'object' && !Array.isArray(nested)) {
    metrics = toMetricMap(nested);
  } else {
    metrics = {};
    Object.entries(item).forEach(([k, v]) => {
      if (RESERVED_SAMPLE_KEYS.has(k)) return;
      const num = pickNumber(v);
      if (num !== null) metrics[k] = num;
    });
  }
  return { id: String(id), question: String(question), group: String(group), metrics };
}

/** 归一化实验详情（兼容核心返回的 camelCase / snake_case 字段） */
export function normalizeRunDetail(input: unknown): HarnessRunDetail {
  const raw = (input && typeof input === 'object' ? input : {}) as AnyRec;
  const experimentId = String(
    raw.experimentId ?? raw.experiment_id ?? raw.id ?? raw.runId ?? raw.run_id ?? '',
  );
  const metricSource =
    raw.metrics ?? raw.metricValues ?? raw.metric_values ?? raw.summary?.metrics ?? raw.summary;
  const samplesRaw =
    raw.samples ?? raw.cases ?? raw.rows ?? raw.results ?? raw.records ?? raw.details ?? raw.items;
  const samples = Array.isArray(samplesRaw)
    ? samplesRaw.map((s, i) => normalizeSample((s && typeof s === 'object' ? s : {}) as AnyRec, i))
    : [];
  return {
    experimentId,
    name: raw.name ?? raw.experimentName ?? null,
    target: raw.target ?? raw.targetName ?? raw.target_name ?? null,
    dataset: raw.dataset ?? raw.datasetName ?? raw.dataset_name ?? null,
    metrics: Array.isArray(raw.metrics)
      ? raw.metrics.map((m: unknown) =>
          typeof m === 'string' ? m : String((m as AnyRec)?.name ?? (m as AnyRec)?.metric ?? ''),
        )
      : undefined,
    startedAt: raw.startedAt ?? raw.started_at ?? raw.createdAt ?? raw.created_at ?? null,
    durationMs: pickNumber(raw.durationMs ?? raw.duration_ms ?? raw.elapsedMs ?? raw.elapsed_ms),
    metricValues: toMetricMap(metricSource),
    samples,
    raw,
  };
}

/** 获取已注册指标 */
export function listMetrics(): Promise<HarnessCatalogItem[]> {
  return harnessClient.get<HarnessCatalogItem[]>('/harness/metrics').then((r) => r.data);
}

/** 获取已注册评测目标 */
export function listTargets(): Promise<HarnessCatalogItem[]> {
  return harnessClient.get<HarnessCatalogItem[]>('/harness/targets').then((r) => r.data);
}

/** 获取已注册数据集 */
export function listDatasets(): Promise<HarnessCatalogItem[]> {
  return harnessClient.get<HarnessCatalogItem[]>('/harness/datasets').then((r) => r.data);
}

/** 运行一次评测实验（耗时较长，单独放宽超时） */
export function runHarness(body: HarnessRunRequest): Promise<Record<string, unknown>> {
  return harnessClient
    .post<Record<string, unknown>>('/harness/run', body, { timeout: 300000 })
    .then((r) => r.data);
}

/** 已保存实验列表（摘要） */
export function getRuns(): Promise<HarnessRunSummary[]> {
  return harnessClient.get<HarnessRunSummary[]>('/harness/runs').then((r) => r.data);
}

/** 完整实验结果 */
export function getRun(experimentId: string): Promise<Record<string, unknown>> {
  return harnessClient
    .get<Record<string, unknown>>(`/harness/runs/${encodeURIComponent(experimentId)}`)
    .then((r) => r.data);
}

/** 多实验结果对比 */
export function compare(ids: string[]): Promise<HarnessCompareResult> {
  return harnessClient
    .get<HarnessCompareResult>('/harness/compare', { params: { ids: ids.join(',') } })
    .then((r) => r.data);
}

/** 回归门禁：当前实验 vs 基线实验 */
export function gate(runId: string, baselineId: string, rules?: string): Promise<HarnessGateResult> {
  return harnessClient
    .get<HarnessGateResult>('/harness/gate', {
      params: { run_id: runId, baseline_id: baselineId, ...(rules ? { rules } : {}) },
    })
    .then((r) => r.data);
}

export default {
  listMetrics,
  listTargets,
  listDatasets,
  runHarness,
  getRuns,
  getRun,
  compare,
  gate,
};
