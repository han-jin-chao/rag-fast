import axios from 'axios';

/**
 * 压测结果可视化专用 axios 实例。
 * baseURL 指向 AI 服务前缀 /ai（由部署层反代到 FastAPI 服务）。
 */
const benchmarkClient = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

/** 逐条压测结果 */
export interface BenchmarkSeriesItem {
  /** 结果文件名，如 product_c20_r5000.json */
  file: string;
  concurrency: number;
  requests: number;
  success: number;
  failed: number;
  rps: number;
  avgMs: number;
  p50: number;
  p95: number;
  p99: number;
}

/** 汇总指标 */
export interface BenchmarkSummary {
  /** 峰值 QPS */
  maxRps: number;
  /** 最佳 P95（最低尾延迟） */
  bestP95: number;
  /** 总请求数 */
  totalRequests: number;
}

/** 客户端进程数扩展实验 */
export interface BenchmarkScalingItem {
  processes: number;
  rps: number;
}

export interface BenchmarkResults {
  series: BenchmarkSeriesItem[];
  summary: BenchmarkSummary;
  scaling: BenchmarkScalingItem[];
}

/** 读取压测结果聚合数据 GET /api/benchmark/results */
export function getBenchmarkResults(): Promise<BenchmarkResults> {
  return benchmarkClient
    .get<BenchmarkResults>('/api/benchmark/results')
    .then((res) => res.data);
}