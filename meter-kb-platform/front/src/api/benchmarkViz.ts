import axios from 'axios';

/** 单条压测结果（字段与后端 benchmark.py 聚合结构一致） */
export interface BenchmarkSeriesItem {
  /** 结果文件名，如 retrieval_c10_r100.json */
  file: string;
  /** 并发数 */
  concurrency: number;
  /** 总请求数 */
  requests: number;
  /** 成功数 */
  success: number;
  /** 失败数 */
  failed: number;
  /** 吞吐量（请求/秒） */
  rps: number | null;
  /** 平均延迟（ms） */
  avgMs: number | null;
  /** P50 延迟（ms） */
  p50: number | null;
  /** P95 延迟（ms） */
  p95: number | null;
  /** P99 延迟（ms） */
  p99: number | null;
}

/** 汇总指标 */
export interface BenchmarkSummary {
  /** 峰值 QPS */
  maxRps: number;
  /** 最佳 P95（ms，越小越好） */
  bestP95: number;
  /** 总请求数 */
  totalRequests: number;
}

export interface BenchmarkResults {
  series: BenchmarkSeriesItem[];
  summary: BenchmarkSummary;
}

/** AI 服务（端口 8001）实例：压测结果走 /ai 前缀 */
const aiRequest = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

/** 拉取压测结果聚合数据 */
export async function getBenchmarkResults(): Promise<BenchmarkResults> {
  const { data } = await aiRequest.get<BenchmarkResults>('/benchmark/results');
  return data;
}