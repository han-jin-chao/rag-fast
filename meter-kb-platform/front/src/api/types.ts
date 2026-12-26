// 与后端 API 契约对应的类型定义

/** 统一响应结构 */
export interface ApiResponse<T = unknown> {
  code: number;
  message: string;
  data: T;
}

/** 分页数据结构 */
export interface PageData<T> {
  records: T[];
  total: number;
}

/** 用户信息 */
export interface UserInfo {
  id: number;
  username: string;
  nickname: string;
  role: 'USER' | 'ADMIN' | 'REVIEWER';
  department?: string;
}

/** 登录返回 */
export interface LoginResult {
  token: string;
  user: UserInfo;
}

/** 聊天模式 */
export type ChatMode = 'fast' | 'deep' | 'auto';

/** 会话 */
export interface Conversation {
  id: number;
  title: string;
  mode: ChatMode;
  createTime: string;
  updateTime: string;
}

/** 历史消息 */
export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  /** Agent 工具调用 / 分流 / 告警轨迹（JSON 反序列化后的数组） */
  trace?: unknown[];
  createTime: string;
}

/** 文件状态 */
export type FileStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'INGESTED';

/** 文件记录 */
export interface FileItem {
  id: number;
  fileName: string;
  fileSize: number;
  status: FileStatus;
  auditRemark?: string;
  ingested?: number;
  /** 该文件在向量库中的块数（个人文件页也会返回） */
  chunks?: number;
  /** 上传人昵称（管理端列表返回） */
  uploaderName?: string;
  createTime: string;
}

// --------------------------- 知识库管理（管理员） --------------------------- //

/** 向量库中的单个文件 */
export interface VectorFileItem {
  fileName: string;
  /** 该文件的向量块数（子块） */
  chunks: number;
  /** 该文件的母块数（子母索引） */
  parentCount?: number;
}

/** 向量库统计 */
export interface VectorStats {
  files: VectorFileItem[];
  fileCount: number;
  chunkCount: number;
  /** 母块总数（子母索引） */
  parentCount?: number;
}

/** 子母索引：母块及其下属子块 */
export interface ParentChunk {
  parentId: string;
  text: string;
  children: { id: string; text: string; index: number }[];
}

/** 某文件的子母索引结构 */
export interface DocumentChunks {
  fileName: string;
  parents: ParentChunk[];
  childCount: number;
}

/** 检索结果条目 */
/** 知识库检索结果：文件级聚合（每个文件一条），可预览全文 / 下载 */
export interface SearchResult {
  fileName: string;
  /** KbFile.id，游离文件（未走上传流程）为 null；预览/下载按 fileName 进行，不依赖此字段 */
  fileId: number | null;
  score: number;
  /** 命中片段（内容检索=最高分块文本；标题检索为空） */
  snippet: string;
  matchType: 'content' | 'title';
  /** 子母索引：命中子块所属母块 ID 与母块全文 */
  parentId?: string;
  parentText?: string;
}

/** 用户管理记录 */
export interface UserItem {
  id: number;
  username: string;
  nickname: string;
  role: 'USER' | 'ADMIN' | 'REVIEWER';
  department?: string;
  status: 0 | 1;
  createTime: string;
}

/** 平台总览指标（来自 AI 服务 /ops/overview） */
export interface PlatformOverview {
  documents: { files: number; chunks: number; pending: number };
  token: {
    today: number;
    week: number;
    month: number;
    calls: number;
    cacheHits: number;
    cacheHitRate: number;
    prompt: number;
    completion: number;
  };
  mcp: {
    enabled?: boolean;
    transport?: string;
    connected: boolean;
    server?: string;
    tools: string[];
    lastError?: string | null;
    metrics?: Record<string, number>;
  };
  eval: { runs: number; latestPassRate: number | null; cases: number };
  health: string;
  error?: string;
}

/** 统计数据 */
export interface Stats {
  userCount: number;
  fileCount: number;
  conversationCount: number;
  pendingCount: number;
  overview?: PlatformOverview;
  tokenStatus?: TokenStatus;
  quota?: MyQuota;
  health?: {
    overall: string;
    components?: { name: string; status: string; latencyMs: number | null; detail?: string }[];
    alerts?: string[];
    checkedAt?: string;
  };
  eval?: Record<string, unknown>;
}

// --------------------------- 评测 & 质控 --------------------------- //

/** 评测用例 */
export interface EvalCase {
  id: number;
  groupName: string;
  /** 用例编号 */
  caseCode?: string;
  /** 用例分类 */
  category?: string;
  /** 优先级 */
  priority?: 'P0' | 'P1' | 'P2';
  /** 前置条件 */
  precondition?: string;
  /** 验收标准 */
  acceptanceCriteria?: string;
  /** 负责人 */
  owner?: string;
  /** 标签 */
  tags?: string;
  /** 难度 */
  difficulty?: 'easy' | 'medium' | 'hard';
  /** 测试类型 */
  testType?: string;
  /** 版本 */
  version?: string;
  /** 用例状态 */
  status?: 'active' | 'deprecated';
  question: string;
  expectedAnswer?: string;
  /** 期望召回文档，多个用逗号分隔 */
  expectedDocs?: string;
  /** 1 参与评测 / 0 停用 */
  enabled: number;
  /** 来源：manual 人工创建 / chat 对话评测轨迹沉淀 */
  source?: 'manual' | 'chat';
  createTime: string;
}

/** 用例统计（按维度聚合） */
export interface EvalCaseStats {
  total: number;
  byGroup: { name: string; count: number }[];
  byCategory: { name: string; count: number }[];
  byPriority: { name: string; count: number }[];
  byStatus: { name: string; count: number }[];
}

/** 批量导入结果 */
export interface EvalCaseImportResult {
  imported: number;
  skipped: number;
  errors: string[];
  total: number;
}

/** 评测方案：可复用的一组评测参数 */
export interface EvalPlan {
  id: number;
  name: string;
  mode: ChatMode;
  k: number;
  groupName: string;
  passThreshold?: number | null;
  weightsJson?: string;
  caseIdsJson?: string;
  createTime: string;
}

/** 分组预设：业务分组的用途说明 + 当前用例数 */
export interface EvalGroupPreset {
  name: string;
  description: string;
  caseCount: number;
}

/** 对话评测轨迹 */
export interface ChatEvalTrace {
  id: number;
  conversationId?: string;
  messageId?: number;
  question: string;
  answer?: string;
  sources: string[];
  mode?: string;
  latencyMs?: number;
  promoted: boolean;
  username?: string;
  createTime: string;
}

export type EvalRunStatus = 'RUNNING' | 'DONE' | 'FAILED';

/** 分组统计 */
export interface EvalGroupStat {
  total: number;
  passed: number;
  passRate: number | null;
  avgRecall: number | null;
  avgHallucination: number | null;
}

/** 评测聚合指标（来自 AI 服务） */
export interface EvalMetrics {
  total: number;
  passed: number;
  passRate: number | null;
  avgRecall: number | null;
  avgPrecision: number | null;
  avgMrr: number | null;
  avgBleu: number | null;
  avgRouge: number | null;
  avgCitation: number | null;
  avgHallucination: number | null;
  byGroup: Record<string, EvalGroupStat>;
  mode?: string;
  k?: number;
  totalLatencyMs?: number;
}

/** 评测逐条结果 */
export interface EvalResultItem {
  id: number;
  runId: number;
  caseId: number | null;
  groupName: string;
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  rankedDocs?: string;
  answer: string;
  recallAtK: number | null;
  precisionAtK: number | null;
  mrr: number | null;
  hitAtK: number | null;
  citationAccuracy: number | null;
  hallucinationRate: number | null;
  unsupported?: string;
  bleu: number | null;
  rougeL: number | null;
  passed: boolean;
  failReason?: string | null;
  errorMsg?: string | null;
  latencyMs: number | null;
  manualScore?: number | null;
  manualErrorType?: string | null;
  manualComment?: string | null;
  /** 用例各指标得分（key = 指标名） */
  scores?: Record<string, number | null>;
  /** 来源标记（cases 表用） */
  source?: string | null;
  dataset?: string | null;
  group?: string | null;
}

/** 评测批次（results 仅详情接口返回） */
export interface EvalRun {  id: number;
  name: string;
  status: EvalRunStatus;
  mode: ChatMode;
  k: number;
  caseCount: number;
  passCount: number;
  passRate: number | null;
  avgRecall: number | null;
  avgPrecision: number | null;
  avgMrr: number | null;
  avgBleu: number | null;
  avgRouge: number | null;
  avgCitation: number | null;
  avgHallucination: number | null;
  errorMsg?: string | null;
  planId?: number | null;
  planName?: string | null;
  createTime: string;
  results: EvalResultItem[] | null;
}

// --------------------------- 评测仪表盘 --------------------------- //

/** 评测趋势点：固定字段 + 动态指标名（值为数值或 null） */
export interface EvalTrendPoint {
  runId?: number;
  time?: string;
  passRate?: number | null;
  [metric: string]: string | number | null | undefined;
}

/** 评测雷达指标点 */
export interface EvalRadarMetric {
  /** 指标名（原始 key） */
  metric: string;
  /** 展示名 */
  name: string;
  avg: number | null;
  min: number | null;
  max: number | null;
  target?: number | null;
}

/** 评测仪表盘数据（/eval/dashboard） */
export interface EvalDashboardData {
  trend: EvalTrendPoint[];
  radar: EvalRadarMetric[];
  latest: {
    summary?: { passRate?: number | null } | null;
    cases?: EvalResultItem[];
  } | null;
  groups: Record<string, EvalGroupStat>;
  runCount?: number;
}

/** 评测用例得分行（cases / badCases 表） */
export interface EvalCaseScoreRow {
  id?: number | string | null;
  caseId?: number | string | null;
  question?: string;
  expectedAnswer?: string;
  answer?: string;
  passed?: boolean;
  /** 各指标得分（key = 指标名） */
  scores?: Record<string, number | null>;
  source?: string | null;
  dataset?: string | null;
  group?: string | null;
  [key: string]: unknown;
}

/** 配置优化建议的单条变更 */
export interface EvalOptimizeChange {
  section: string;
  mode?: string;
  key: string;
  desc?: string;
  old: unknown;
  new: unknown;
}

/** 配置优化建议 */
export interface EvalOptimizeSuggestion {
  id?: string;
  ruleId?: string;
  name?: string;
  level?: string;
  metric?: string;
  observed?: number | null;
  threshold?: number | null;
  title?: string;
  reason?: string;
  changes?: EvalOptimizeChange[];
}

// --------------------------- Token 计量与配额中台 --------------------------- //

/** Token 计量开关与降本策略 */
export interface TokenStatus {
  enabled: boolean;
  quotaEnabled: boolean;
  quotaPeriod: string;
  quotaDefault: number;
  trimContext: boolean;
  contextTokenBudget: number;
  cacheEnabled: boolean;
  cacheSimilarity: number;
  dbPath: string;
  role: string;
}

/** 用量汇总 */
export interface TokenSummary {
  days: number;
  calls: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cacheHits: number;
  byScene: { scene: string; calls: number; tokens: number }[];
  byUser: { user_id: string; username: string; tokens: number; calls: number }[];
}

/** 调用明细流水（一条 = 一次模型调用） */
export interface TokenUsageRecord {
  id: number;
  ts: number;
  user_id: string;
  username: string;
  role: string;
  department: string;
  scene: string;
  mode: string;
  thread_id: string;
  run_id: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  cache_hit: number;
}

/** 按天用量 */
export interface TokenDailyPoint {
  day: string;
  tokens: number;
  calls: number;
}

/** 用户配额 */
export interface TokenQuota {
  user_id: string;
  username: string;
  quota: number;
  used: number;
  period: string;
  period_key: string;
  status: number;
  effectiveUsed: number;
  remaining: number;
}

/** 我的配额与周期余量 */
export interface MyQuota {
  allowed: boolean;
  userId: string;
  quota: number;
  used: number;
  estimated: number;
  remaining: number;
  period: string;
  periodKey: string;
  enabled: boolean;
}

/** 管理员总览 */
export interface TokenOverview {
  status: TokenStatus;
  summary: TokenSummary;
  quotas: TokenQuota[];
}