// 与后端 API 契约对应的类型定义

/** 统一响应结构 */
export interface ApiResponse<T = unknown> {
  code: number;
  message: string;
  data: T;
}

/** 分页数据结构（对应后端 PageResult） */
export interface PageData<T> {
  records: T[];
  total: number;
  current?: number;
  size?: number;
  pages?: number;
}

/** 用户角色 */
export type UserRole = 'USER' | 'ADMIN' | 'REVIEWER';

/** 用户信息 */
export interface UserInfo {
  id: number;
  username: string;
  nickname: string;
  role: UserRole;
  department?: string;
  status?: number;
  createTime?: string;
  updateTime?: string;
}

/** 登录返回 */
export interface LoginResult {
  token: string;
  user: UserInfo;
}

/** 聊天模式 */
export type ChatMode = 'fast' | 'deep';

/** 会话 */
export interface Conversation {
  id: string;
  title: string;
  mode?: ChatMode;
  /** 是否多 Agent 协作模式 */
  multi?: boolean;
  createTime?: string;
  updateTime?: string;
}

/** 消息 */
export interface Message {
  id?: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  /** Agent 工具调用 / 分流轨迹 */
  trace?: TraceEvent[];
  createTime?: string;
}

/** 单条工具调用 / Agent 事件轨迹 */
export interface TraceEvent {
  type?: string;
  name?: string;
  agent?: string;
  content?: string;
  data?: Record<string, unknown>;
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
  chunks?: number;
  uploaderName?: string;
  createTime?: string;
  updateTime?: string;
}

/** 检索结果条目 */
export interface SearchResult {
  fileName: string;
  fileId: number | null;
  score: number;
  snippet: string;
  matchType?: 'content' | 'title';
  parentId?: string;
  parentText?: string;
}

// --------------------------- 商品中心 --------------------------- //

/** 商品（型号维度） */
export interface CatalogItem {
  model: string;
  category: string;
  specs: Record<string, string>;
  price: number;
  stock: number;
  leadTime: string;
  certs: string[];
}

/** 素材 */
export interface MaterialItem {
  mid: string;
  model: string;
  kind: 'datasheet' | 'image' | 'copy' | string;
  title: string;
  content: string;
}

/** 销售对话记录 */
export interface SalesLog {
  sid: string;
  customer: string;
  sales: string;
  turns: { role: string; content: string }[];
}

// --------------------------- 多 Agent 协作 --------------------------- //

/** 图节点 */
export interface GraphNode {
  id: string;
  label: string;
  desc?: string;
}

/** 图边 */
export interface GraphEdge {
  from: string;
  to: string;
  when?: string;
}

/** Agent 图结构 */
export interface AgentGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

/** Agent 运行批次 */
export interface AgentRun {
  runId: string;
  task?: string;
  mode?: ChatMode;
  status?: 'RUNNING' | 'SUCCESS' | 'FAILED';
  answer?: string;
  threadId?: string;
  createTime?: string;
}

/** Agent 运行事件（payload 为 JSON 字符串） */
export interface AgentRunEvent {
  id: number;
  runId: string;
  seq: number;
  eventType: string;
  node?: string;
  payload?: string;
  createTime?: string;
}

// --------------------------- 评测 --------------------------- //

export type EvalRunStatus = 'RUNNING' | 'SUCCESS' | 'FAILED';

/** 评测用例 */
export interface EvalCase {
  id: number;
  groupName: string;
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: number;
  createTime?: string;
}

/** 评测批次 */
export interface EvalRun {
  id: number;
  name: string;
  status: EvalRunStatus;
  mode?: ChatMode;
  k?: number;
  caseCount: number;
  passCount: number;
  passRate: number | null;
  avgRecall?: number | null;
  errorMsg?: string | null;
  createTime?: string;
}

// --------------------------- Token 计量与配额 --------------------------- //

/** 用户配额 */
export interface TokenQuota {
  userId: string;
  username: string;
  quota: number;
  used: number;
  period: string;
  remaining: number;
}

/** 我的配额 */
export interface MyQuota {
  allowed: boolean;
  quota: number;
  used: number;
  estimated: number;
  remaining: number;
  period: string;
  enabled: boolean;
}

/** 用量汇总 */
export interface TokenSummary {
  calls: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cacheHits: number;
}

/** 调用明细流水 */
export interface TokenUsageRecord {
  id: number;
  ts: number;
  username: string;
  scene: string;
  mode: string;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  latencyMs: number;
}

/** 按天用量 */
export interface TokenDailyPoint {
  day: string;
  tokens: number;
  calls: number;
}

// --------------------------- 运维监控 --------------------------- //

/** MCP 状态 */
export interface McpStatus {
  enabled?: boolean;
  transport?: string;
  connected: boolean;
  server?: string;
  tools?: string[];
  lastError?: string | null;
}

/** 健康检查 */
export interface HealthStatus {
  status: string;
  mcp?: McpStatus | null;
  components?: { name: string; status: string; latencyMs: number | null; detail?: string }[];
  alerts?: string[];
  checkedAt?: string;
}

/** 入库进度 */
export interface IngestStatus {
  running: boolean;
  lastResult?: unknown;
  lastTime?: string;
}

/** 平台统计（Dashboard KPI，字段按后端实际返回容错） */
export interface DashboardStats {
  users?: number;
  userCount?: number;
  conversations?: number;
  conversationCount?: number;
  files?: number;
  fileCount?: number;
  agentRuns?: number;
  agentRunCount?: number;
  pending?: number;
  pendingFiles?: number;
  todayTokens?: number;
  todayToken?: number;
  [key: string]: unknown;
}

/** 审计日志 */
export interface AuditLog {
  id?: number;
  action?: string;
  operator?: string;
  target?: string;
  targetType?: string;
  detail?: string;
  result?: string;
  ip?: string;
  createTime?: string;
  [key: string]: unknown;
}

/** 配置项（结构随后端返回，宽松处理） */
export interface ConfigItem {
  key?: string;
  value?: unknown;
  group?: string;
  description?: string;
  [key: string]: unknown;
}

/** MCP 工具 */
export interface McpTool {
  name: string;
  description?: string;
  inputSchema?: Record<string, unknown>;
  [key: string]: unknown;
}

/** 评测方案 */
export interface EvalPlan {
  id: number;
  name: string;
  groupName?: string;
  caseIds?: number[];
  caseCount?: number;
  status?: string;
  createTime?: string;
  [key: string]: unknown;
}

/** 评测轨迹 */
export interface EvalTrace {
  id: number;
  runId?: number;
  caseId?: number;
  question?: string;
  answer?: string;
  score?: number | null;
  status?: string;
  createTime?: string;
  [key: string]: unknown;
}

/** 评测结果 */
export interface EvalResult {
  id: number;
  caseId?: number;
  question?: string;
  answer?: string;
  score?: number | null;
  [key: string]: unknown;
}
