import axios from 'axios';

/**
 * 质量门禁可视化专用 axios 实例。
 * AI 服务（FastAPI，端口 8001）在网关 / 开发服务器上挂载于 `/ai` 前缀，
 * 故这里单独建实例并设置 baseURL，与主站 `/api`（Spring Boot）解耦。
 */
const qualityClient = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

// 携带登录态（该端点无需鉴权，带上 token 便于网关统一校验）
qualityClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

/** 单元测试套件计数 */
export interface QualitySuite {
  name: string;
  count: number;
}

/** 单元测试汇总 */
export interface QualityTests {
  total: number;
  passed: number;
  failed: number;
  passRate: number;
  suites: QualitySuite[];
}

/** CI 流水线状态 */
export interface QualityCi {
  name: string;
  status: string;
  triggers: string;
}

/** 门禁违规项 */
export interface QualityGateViolation {
  metric: string;
  op: string;
  threshold: number;
  actual: number | null;
  weight?: number;
}

/** 评测质量门禁 */
export interface QualityEvalGate {
  passed: boolean;
  score: number | null;
  violations: QualityGateViolation[];
}

/** 失败分类聚合项 */
export interface QualityFailureItem {
  reason: string;
  count: number;
}

/** 质量门禁总览 */
export interface QualitySummary {
  tests: QualityTests;
  ci: QualityCi[];
  evalGate: QualityEvalGate;
  failureTaxonomy: QualityFailureItem[];
}

/** 获取质量门禁总览（单测 / CI / 评测门禁 / 失败分类） */
export async function getQualitySummary(): Promise<QualitySummary> {
  const { data } = await qualityClient.get<QualitySummary>('/quality/summary');
  return data;
}