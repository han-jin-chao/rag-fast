import axios from 'axios';

/**
 * 质量门禁可视化 API（独立 axios 实例）。
 * baseURL 固定为 /ai（AI 服务网关前缀），与主请求实例解耦。
 */
export const qualityHttpClient = axios.create({
  baseURL: '/ai',
  timeout: 15000,
});

/** 测试套件（单个测试文件） */
export interface QualityTestSuite {
  name: string;
  count: number;
}

/** 测试快照（以 CI 为准） */
export interface QualityTests {
  total: number;
  passed: number;
  failed: number;
  passRate: number;
  note?: string;
  suites: QualityTestSuite[];
}

/** CI 流水线 */
export interface QualityCi {
  name: string;
  status: string;
  triggers: string;
  file?: string;
}

/** 门禁违规项 */
export interface QualityViolation {
  id?: string;
  group?: string;
  reason?: string;
  value?: number | null;
  threshold?: number | null;
}

/** 评测门禁结论 */
export interface QualityEvalGate {
  available: boolean;
  runId?: string | null;
  datasetId?: string | null;
  report?: string | null;
  passed?: boolean | null;
  score?: number | null;
  threshold?: number | null;
  metric?: string | null;
  caseCount?: number;
  violations: QualityViolation[];
}

/** 失败分类聚合桶 */
export interface QualityFailureBucket {
  reason: string;
  count: number;
}

/** 质量门禁总览 */
export interface QualitySummary {
  generatedAt?: string;
  source?: { reportsDir?: string | null; workflowsDir?: string | null };
  tests: QualityTests;
  ci: QualityCi[];
  evalGate: QualityEvalGate;
  failureTaxonomy: QualityFailureBucket[];
}

/** 拉取质量门禁总览 */
export async function getQualitySummary(): Promise<QualitySummary> {
  const { data } = await qualityHttpClient.get<QualitySummary>('/api/quality/summary');
  return data;
}