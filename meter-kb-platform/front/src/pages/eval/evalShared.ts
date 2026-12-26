/**
 * 评测中心共享层：指标文案映射、状态语义色、接口弱类型收敛。
 *
 * 桌面页与移动页共用同一份口径，避免两处各写一套映射导致数字漂移。
 */
import type {
  EvalGroupStat,
  EvalOptimizeSuggestion,
  EvalRadarMetric,
  EvalResultItem,
  EvalRunStatus,
  EvalTrendPoint,
} from '../../api/types';
import type { StatusTone } from '../../components/ui';
import { brand, semantic } from '../../theme/tokens';

/* ============================ 指标文案 ============================ */

/** 指标中文名映射 */
export const METRIC_LABELS: Record<string, string> = {
  faithfulness: '忠实度',
  answer_relevancy: '答案相关性',
  context_precision: '上下文精确率',
  context_recall: '上下文召回率',
  answer_correctness: '答案正确性',
  bleu: 'BLEU',
  rougeL: 'ROUGE-L',
  citationAccuracy: '引用准确率',
  hallucinationRate: '幻觉率',
  recallAtK: 'Recall@K',
  passRate: '通过率',
  avgRecall: '平均召回',
  avgPrecision: '平均精确率',
  avgMrr: '平均 MRR',
  avgBleu: '平均 BLEU',
  avgRouge: '平均 ROUGE-L',
  avgCitation: '平均引用准确率',
  avgHallucination: '平均幻觉率',
};

/** 指标 key → 展示名；未知 key 原样返回 */
export function metricLabel(key: string): string {
  return METRIC_LABELS[key] || key;
}

/* ============================ 语义色映射 ============================ */

/** 规则 / 建议级别 → 语义色（原 antd Tag 的 red/orange/blue 收敛为设计系统色调） */
const LEVEL_TONE: Record<string, StatusTone> = {
  high: 'error',
  medium: 'warning',
  low: 'info',
};

/** 级别 → 语义色；未知级别走中性色 */
export function levelTone(level?: string | null): StatusTone {
  return LEVEL_TONE[level ?? ''] ?? 'neutral';
}

/** 批次状态 → 语义色 + 文案 */
export const STATUS_META: Record<EvalRunStatus, { tone: StatusTone; label: string }> = {
  RUNNING: { tone: 'info', label: '评测中' },
  DONE: { tone: 'success', label: '已完成' },
  FAILED: { tone: 'error', label: '失败' },
};

/** 批次状态 → 语义色 + 文案；未知状态原样展示 */
export function statusMeta(status: string): { tone: StatusTone; label: string } {
  return STATUS_META[status as EvalRunStatus] ?? { tone: 'neutral', label: status };
}

/* ============================ 接口弱类型收敛 ============================ */

/** 优化看板数据（/api/eval/dashboard 返回体收敛） */
export interface EvalDashboard {
  trend?: EvalTrendPoint[];
  radar?: EvalRadarMetric[];
  latest?: {
    runId?: number;
    summary?: { passRate?: number | null } | null;
    cases?: EvalResultItem[];
  } | null;
  groups?: Record<string, EvalGroupStat>;
  runCount?: number;
  gateRules?: Record<string, { op: string; threshold: number | string }>;
}

/** 把 /api/eval/dashboard 的弱类型返回收敛为页面强类型视图 */
export function asEvalDashboard(raw: unknown): EvalDashboard {
  return (raw ?? {}) as EvalDashboard;
}

/** 优化规则行 */
export interface EvalRule {
  id: string;
  name: string;
  level?: string;
  metric?: string;
  condition?: string;
  reason?: string;
}

/** 优化规则列表 + 自动优化开关（/api/eval/optimize/rules 返回体收敛） */
export interface EvalRulesData {
  rules?: EvalRule[];
  autoOptimize?: boolean;
  autoOptimizeMode?: string;
}

/** 把 /api/eval/optimize/rules 的弱类型返回收敛为页面强类型视图 */
export function asEvalRulesData(raw: unknown): EvalRulesData {
  return (raw ?? {}) as EvalRulesData;
}

/** 生成优化建议返回体（/api/eval/optimize/suggest） */
export interface EvalSuggestResult {
  suggestions?: EvalOptimizeSuggestion[];
}

/** 一键应用返回体（/api/eval/optimize/apply） */
export interface EvalApplyResult {
  applied?: number;
  savedSections?: string[];
}

/** 收敛 /api/eval/optimize/suggest 的弱类型返回 */
export function asEvalSuggestResult(raw: unknown): EvalSuggestResult {
  return (raw ?? {}) as EvalSuggestResult;
}

/** 收敛 /api/eval/optimize/apply 的弱类型返回 */
export function asEvalApplyResult(raw: unknown): EvalApplyResult {
  return (raw ?? {}) as EvalApplyResult;
}

/* ============================ 图表色板 ============================ */

/**
 * 图表色板：ECharts 渲染到 canvas，无法使用 CSS 变量，故直接取设计令牌值。
 * 禁止在图表配置里硬编码色值。
 */
export const CHART_TONES = {
  primary: brand.primary,
  success: semantic.success,
  warning: semantic.warning,
} as const;
