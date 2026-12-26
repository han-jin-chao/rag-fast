// 各业务模块 API，路径与字段严格遵循后端契约
import { http } from '../lib/http';
import type {
  AgentGraph,
  AgentRun,
  AgentRunEvent,
  AssessCommission,
  AssessPeriod,
  AssessRule,
  AssessScore,
  AssessTarget,
  AuditLog,
  CatalogMaterialsResult,
  CatalogSalesResult,
  ClusterDispatchResult,
  ClusterNode,
  ClusterRoute,
  Conversation,
  CsHandoff,
  CsQcRecord,
  CsQcRule,
  CsSatisfaction,
  CsTag,
  DashboardStats,
  DwDaily,
  DwEvent,
  DwExport,
  DwMetric,
  DwReport,
  DwReportSeries,
  EvalCase,
  EvalPlan,
  EvalResult,
  EvalRun,
  EvalTrace,
  FileItem,
  HealthStatus,
  IngestStatus,
  LoginResult,
  MatGenerate,
  MatGrant,
  MatTag,
  MaterialItem,
  McpCallLog,
  McpRegistryItem,
  McpStatus,
  McpTool,
  Message,
  MyQuota,
  PageData,
  ProductQueryResult,
  SalesLog,
  TokenDailyPoint,
  TokenQuota,
  TokenSummary,
  TokenUsageRecord,
  UserInfo,
} from './types';

/** 认证相关 */
export const authApi = {
  login: (data: { username: string; password: string }) =>
    http.post<LoginResult>('/api/auth/login', data),
  register: (data: { username: string; password: string; nickname: string; department?: string }) =>
    http.post<UserInfo>('/api/auth/register', data),
  logout: () => http.post<null>('/api/auth/logout'),
  me: () => http.get<UserInfo>('/api/auth/me'),
};

/** 运维监控：健康检查 / 入库进度 / 概览 */
export const opsApi = {
  health: () => http.get<HealthStatus>('/api/ops/health'),
  mcpStatus: () => http.get<Record<string, unknown>>('/api/ops/mcp/status'),
  // 契约端点（与上方历史方法并存，页面统一走契约）
  ingestProgress: () => http.get<IngestStatus>('/api/ops/ingest/progress'),
  overview: () => http.get<Record<string, unknown>>('/api/ops/overview'),
};

/** MCP 工具 */
export const mcpApi = {
  status: () => http.get<McpStatus>('/api/mcp/status'),
  tools: () => http.get<McpTool[]>('/api/mcp/tools'),
  call: (data: { name: string; args?: Record<string, unknown> }) =>
    http.post<unknown>('/api/mcp/call', data),
};

/** 平台统计 */
export const statsApi = {
  overview: () => http.get<DashboardStats>('/api/stats'),
};

/** 会话相关 */
export const conversationApi = {
  list: (params?: { page?: number; size?: number }) =>
    http.get<Conversation[]>('/api/conversations', params),
  create: (data: { title?: string; mode?: string; multi?: boolean }) =>
    http.post<Conversation>('/api/conversations', data),
  update: (id: string, data: { title?: string; mode?: string; multi?: boolean }) =>
    http.put<Conversation>(`/api/conversations/${id}`, data),
  remove: (id: string) => http.delete<null>(`/api/conversations/${id}`),
  messages: (id: string) => http.get<Message[]>(`/api/conversations/${id}/messages`),
};

/** 文件相关 */
export const fileApi = {
  upload: (file: File) => http.upload<FileItem>('/api/files', file),
  list: (params: { page?: number; size?: number; status?: string; keyword?: string }) =>
    http.get<PageData<FileItem>>('/api/files', params),
  pending: () => http.get<FileItem[]>('/api/files/pending'),
  audit: (id: number, data: { status: string; remark?: string }) =>
    http.post<null>(`/api/files/${id}/audit`, data),
  remove: (id: number) => http.delete<null>(`/api/files/${id}`),
  download: (id: number, fileName: string) =>
    http.download(`/api/files/${id}/download`, fileName),
  content: (id: number) =>
    http.get<{ content?: string; [key: string]: unknown }>(`/api/files/${id}/content`),
};

/** 知识库管理（ADMIN） */
export const kbAdminApi = {
  files: (params: { page?: number; size?: number; status?: string; keyword?: string }) =>
    http.get<PageData<FileItem>>('/api/admin/kb/files', params),
  vectors: (params: { page?: number; size?: number; keyword?: string }) =>
    http.get<PageData<Record<string, unknown>>>('/api/admin/kb/vectors', params),
  chunks: (name: string) =>
    http.get<Record<string, unknown>[]>(`/api/admin/kb/documents/${encodeURIComponent(name)}/chunks`),
  rebuild: () => http.post<unknown>('/api/admin/kb/rebuild'),
  ingest: () => http.post<unknown>('/api/admin/kb/ingest'),
  ingestStatus: () => http.get<IngestStatus>('/api/admin/kb/ingest-status'),
  syncFiles: () => http.get<unknown>('/api/admin/kb/sync-files'),
  deleteVectors: (data: Record<string, unknown>) =>
    http.post<unknown>('/api/admin/kb/vectors/delete', data),
  clearVectors: () => http.post<unknown>('/api/admin/kb/vectors/clear'),
};

/**
 * 知识库检索。
 * 注意：后端暂无独立 /api/search 检索端点，这里以文件列表 + 内容预览做降级实现。
 */
export const searchApi = {
  files: (params: { page?: number; size?: number; keyword?: string }) =>
    http.get<PageData<FileItem>>('/api/files', params),
  content: (id: number) =>
    http.get<{ content?: string; [key: string]: unknown }>(`/api/files/${id}/content`),
};

/** 素材库 */
export const materialApi = {
  list: (params?: { page?: number; size?: number; keyword?: string; category?: string }) =>
    http.get<PageData<MaterialItem>>('/api/material-assets', params),
  categories: () => http.get<string[]>('/api/material-assets/categories'),
  create: (data: Partial<MaterialItem>) =>
    http.post<MaterialItem>('/api/material-assets', data),
  update: (id: string, data: Partial<MaterialItem>) =>
    http.put<MaterialItem>(`/api/material-assets/${id}`, data),
  remove: (id: string) => http.delete<null>(`/api/material-assets/${id}`),
};

/** 商品中心（商品 / 素材 / 销售记录） */
export const catalogApi = {
  product: (data: { model: string }) =>
    http.post<ProductQueryResult>('/api/catalog/product', data),
  materials: (params?: Record<string, unknown>) =>
    http.get<MaterialItem[] | CatalogMaterialsResult>('/api/catalog/materials', params),
  searchMaterials: (keyword: string) =>
    http.post<MaterialItem[] | CatalogMaterialsResult>('/api/catalog/materials', { keyword }),
  salesLogs: (params?: Record<string, unknown>) =>
    http.get<PageData<SalesLog> | CatalogSalesResult>('/api/catalog/sales-logs', params),
};

/** 多 Agent 协作 */
export const agentApi = {
  graph: () => http.get<AgentGraph>('/api/agents/graph'),
  runs: (params: { page?: number; size?: number }) =>
    http.get<PageData<AgentRun>>('/api/agents/runs', params),
  runDetail: (runId: string) =>
    http.get<{ run: AgentRun; events: AgentRunEvent[] }>(`/api/agents/runs/${runId}`),
};

/** 评测与质控 */
export const evalApi = {
  groups: () => http.get<string[]>('/api/eval/groups'),
  cases: (params?: { page?: number; size?: number; groupName?: string }) =>
    http.get<PageData<EvalCase>>('/api/eval/cases', params),
  createCase: (data: Partial<EvalCase>) => http.post<EvalCase>('/api/eval/cases', data),
  updateCase: (id: number, data: Partial<EvalCase>) =>
    http.put<EvalCase>(`/api/eval/cases/${id}`, data),
  deleteCase: (id: number) => http.delete<null>(`/api/eval/cases/${id}`),
  runs: (params?: { page?: number; size?: number }) =>
    http.get<PageData<EvalRun>>('/api/eval/runs', params),
  createRun: (data: Record<string, unknown>) => http.post<EvalRun>('/api/eval/runs', data),
  deleteRun: (id: number) => http.delete<null>(`/api/eval/runs/${id}`),
  quick: (data: Record<string, unknown>) => http.post<unknown>('/api/eval/quick', data),
  plans: () => http.get<EvalPlan[]>('/api/eval/plans'),
  createPlan: (data: Partial<EvalPlan>) => http.post<EvalPlan>('/api/eval/plans', data),
  updatePlan: (id: number, data: Partial<EvalPlan>) =>
    http.put<EvalPlan>(`/api/eval/plans/${id}`, data),
  deletePlan: (id: number) => http.delete<null>(`/api/eval/plans/${id}`),
  score: (id: number, data: { score: number }) =>
    http.put<EvalResult>(`/api/eval/results/${id}/score`, data),
  traces: (params?: { page?: number; size?: number }) =>
    http.get<PageData<EvalTrace>>('/api/eval/traces', params),
  promote: (data: Record<string, unknown>) =>
    http.post<unknown>('/api/eval/traces/promote', data),
  evaluateConversation: (id: string, data?: Record<string, unknown>) =>
    http.post<unknown>(`/api/eval/conversations/${id}/evaluate`, data ?? {}),
};

/** Token 计量与配额中台 */
export const tokenApi = {
  status: () => http.get<Record<string, unknown>>('/api/token/status'),
  overview: () => http.get<Record<string, unknown>>('/api/token/overview'),
  summary: () => http.get<TokenSummary>('/api/token/usage/summary'),
  records: (params?: { page?: number; size?: number }) =>
    http.get<PageData<TokenUsageRecord>>('/api/token/usage/records', params),
  daily: (params?: Record<string, unknown>) =>
    http.get<TokenDailyPoint[]>('/api/token/usage/daily', params),
  quota: () => http.get<MyQuota>('/api/token/quota'),
  saveQuota: (data: Record<string, unknown>) => http.post<unknown>('/api/quota', data),
  adminQuotaList: (params?: { page?: number; size?: number }) =>
    http.get<PageData<TokenQuota>>('/api/admin/quota', params),
  adminQuotaSave: (data: Record<string, unknown>) =>
    http.post<unknown>('/api/admin/quota', data),
  resetQuota: (userId: string) => http.post<unknown>(`/api/admin/quota/${userId}/reset`),
};

/** 运行时配置中心 */
export const configApi = {
  get: () => http.get<unknown>('/api/admin/config'),
  save: (data: Record<string, unknown>) => http.put<unknown>('/api/admin/config', data),
  remove: () => http.delete<unknown>('/api/admin/config'),
};

/** 审核管理（仅 ADMIN） */
export const auditApi = {
  list: (params: { page?: number; size?: number; keyword?: string }) =>
    http.get<PageData<AuditLog>>('/api/audit', params),
  mine: (params: { page?: number; size?: number }) =>
    http.get<PageData<AuditLog>>('/api/audit/mine', params),
};

/** SSE 流式请求（fetch + ReadableStream） */
export { readStream, streamChat, streamAgent } from './sse';
export type { SseHandlers, ChatStreamParams, AgentStreamParams } from './sse';

/** 用户管理（仅 ADMIN） */
export const userApi = {
  list: (params: { page?: number; size?: number; keyword?: string }) =>
    http.get<PageData<UserInfo>>('/api/users', params),
  setStatus: (id: number, status: number) =>
    http.put<null>(`/api/users/${id}/status`, { status }),
  setRole: (id: number, role: string) => http.put<null>(`/api/users/${id}/role`, { role }),
  setDepartment: (id: number, department: string) =>
    http.put<null>(`/api/users/${id}/department`, { department }),
  setPassword: (id: number, password: string) =>
    http.put<null>(`/api/users/${id}/password`, { password }),
};

// ============================ 销售考核 ============================ //

export const assessApi = {
  periods: (params?: { keyword?: string; page?: number; size?: number }) =>
    http.get<PageData<AssessPeriod>>('/api/assess/periods', params),
  createPeriod: (data: Record<string, unknown>) =>
    http.post<AssessPeriod>('/api/assess/periods', data),
  updatePeriod: (id: number, data: Record<string, unknown>) =>
    http.put<AssessPeriod>(`/api/assess/periods/${id}`, data),
  removePeriod: (id: number) => http.delete<null>(`/api/assess/periods/${id}`),
  targets: (params?: { periodId?: number; userId?: number; page?: number; size?: number }) =>
    http.get<PageData<AssessTarget>>('/api/assess/targets', params),
  saveTargets: (data: { periodId: number; items: Record<string, unknown>[] }) =>
    http.post<unknown>('/api/assess/targets/batch', data),
  updateTarget: (id: number, data: Record<string, unknown>) =>
    http.put<AssessTarget>(`/api/assess/targets/${id}`, data),
  rules: (params?: { metricCode?: string; enabled?: number }) =>
    http.get<AssessRule[]>('/api/assess/rules', params),
  createRule: (data: Record<string, unknown>) => http.post<AssessRule>('/api/assess/rules', data),
  updateRule: (id: number, data: Record<string, unknown>) =>
    http.put<AssessRule>(`/api/assess/rules/${id}`, data),
  removeRule: (id: number) => http.delete<null>(`/api/assess/rules/${id}`),
  scores: (params?: { periodId?: number; userId?: number; page?: number; size?: number }) =>
    http.get<PageData<AssessScore>>('/api/assess/scores', params),
  saveScores: (data: Record<string, unknown> | Record<string, unknown>[]) =>
    http.post<unknown>('/api/assess/scores', data),
  scoreSummary: (periodId: number) =>
    http.get<Record<string, unknown>>('/api/assess/scores/summary', { periodId }),
  calcCommission: (data: { periodId: number; userId: number; baseAmount: number }) =>
    http.post<AssessCommission>('/api/assess/commission/calc', data),
  commissions: (params?: { periodId?: number; page?: number; size?: number }) =>
    http.get<PageData<AssessCommission>>('/api/assess/commission', params),
};

// ============================ 数据中台 ============================ //

export const dwApi = {
  metrics: (params?: { keyword?: string; enabled?: number; page?: number; size?: number }) =>
    http.get<PageData<DwMetric>>('/api/dw/metrics', params),
  createMetric: (data: Record<string, unknown>) => http.post<DwMetric>('/api/dw/metrics', data),
  updateMetric: (id: number, data: Record<string, unknown>) =>
    http.put<DwMetric>(`/api/dw/metrics/${id}`, data),
  removeMetric: (id: number) => http.delete<null>(`/api/dw/metrics/${id}`),
  track: (data: Record<string, unknown>) => http.post<unknown>('/api/dw/events/track', data),
  events: (params?: { eventName?: string; startDate?: string; endDate?: string; page?: number; size?: number }) =>
    http.get<PageData<DwEvent>>('/api/dw/events', params),
  aggregate: (data: { statDate?: string; metricCodes?: string[] }) =>
    http.post<unknown>('/api/dw/aggregate', data),
  daily: (params?: { statDate?: string; metricCode?: string; page?: number; size?: number }) =>
    http.get<PageData<DwDaily>>('/api/dw/daily', params),
  reports: (params?: { keyword?: string; page?: number; size?: number }) =>
    http.get<PageData<DwReport>>('/api/dw/reports', params),
  createReport: (data: Record<string, unknown>) => http.post<DwReport>('/api/dw/reports', data),
  updateReport: (id: number, data: Record<string, unknown>) =>
    http.put<DwReport>(`/api/dw/reports/${id}`, data),
  removeReport: (id: number) => http.delete<null>(`/api/dw/reports/${id}`),
  buildReport: (data: { reportId?: number; metricCodes?: string[]; chartType?: string }) =>
    http.post<{ items: DwReportSeries[] }>('/api/dw/reports/build', data),
  exports: (params?: { page?: number; size?: number }) =>
    http.get<PageData<DwExport>>('/api/dw/exports', params),
  createExport: (data: { reportId?: number; name?: string }) =>
    http.post<DwExport>('/api/dw/exports', data),
  overview: () => http.get<Record<string, unknown>>('/api/dw/overview'),
};

// ============================ AI 客服 ============================ //

export const csApi = {
  requestHandoff: (data: { conversationId: number; reason?: string }) =>
    http.post<CsHandoff>('/api/cs/handoff', data),
  handoffQueue: () => http.get<CsHandoff[]>('/api/cs/handoff/queue'),
  acceptHandoff: (id: number) => http.post<CsHandoff>(`/api/cs/handoff/${id}/accept`),
  finishHandoff: (id: number) => http.post<CsHandoff>(`/api/cs/handoff/${id}/finish`),
  abandonHandoff: (id: number) => http.post<CsHandoff>(`/api/cs/handoff/${id}/abandon`),
  handoffs: (params?: { page?: number; size?: number; status?: string }) =>
    http.get<PageData<CsHandoff>>('/api/cs/handoff', params),
  submitSatisfaction: (data: { conversationId: number; score: number; tag?: string; comment?: string }) =>
    http.post<CsSatisfaction>('/api/cs/satisfaction', data),
  satisfaction: (conversationId: number) =>
    http.get<CsSatisfaction | null>('/api/cs/satisfaction', { conversationId }),
  tags: (conversationId: number) => http.get<CsTag[]>('/api/cs/tags', { conversationId }),
  addTag: (data: { conversationId: number; tagName: string }) =>
    http.post<CsTag>('/api/cs/tags', data),
  removeTag: (id: number) => http.delete<null>(`/api/cs/tags/${id}`),
  qcRules: (params?: { keyword?: string; enabled?: number; page?: number; size?: number }) =>
    http.get<PageData<CsQcRule>>('/api/cs/qc-rules', params),
  createQcRule: (data: Record<string, unknown>) => http.post<CsQcRule>('/api/cs/qc-rules', data),
  updateQcRule: (id: number, data: Record<string, unknown>) =>
    http.put<CsQcRule>(`/api/cs/qc-rules/${id}`, data),
  removeQcRule: (id: number) => http.delete<null>(`/api/cs/qc-rules/${id}`),
  scanMessage: (data: { conversationId: number; messageId?: number; content: string }) =>
    http.post<unknown>('/api/cs/qc/scan', data),
  qcRecords: (params?: { conversationId?: number; status?: string; page?: number; size?: number }) =>
    http.get<PageData<CsQcRecord>>('/api/cs/qc/records', params),
  reviewQcRecord: (id: number, status: string) =>
    http.post<unknown>(`/api/cs/qc/records/${id}/review`, { status }),
  overview: () => http.get<Record<string, unknown>>('/api/cs/overview'),
};

// ============================ 素材管理 ============================ //

export const matApi = {
  tags: () => http.get<MatTag[]>('/api/mat/tags'),
  createTag: (data: { tagName: string; tagType?: string }) => http.post<MatTag>('/api/mat/tags', data),
  updateTag: (id: number, data: Record<string, unknown>) => http.put<MatTag>(`/api/mat/tags/${id}`, data),
  removeTag: (id: number) => http.delete<null>(`/api/mat/tags/${id}`),
  assetTags: (assetId: number) => http.get<MatTag[]>(`/api/mat/assets/${assetId}/tags`),
  setAssetTags: (assetId: number, tagIds: number[]) =>
    http.post<unknown>(`/api/mat/assets/${assetId}/tags`, { tagIds }),
  grants: (params?: { assetId?: number }) => http.get<MatGrant[]>('/api/mat/grants', params),
  grant: (data: Record<string, unknown>) => http.post<MatGrant>('/api/mat/grants', data),
  removeGrant: (id: number) => http.delete<null>(`/api/mat/grants/${id}`),
  authorizedAssets: () => http.get<PageData<Record<string, unknown>>>('/api/mat/assets/authorized'),
  generate: (data: { assetId?: number; prompt: string; genType?: string }) =>
    http.post<MatGenerate>('/api/mat/generate', data),
  search: (data: { keyword?: string; tagName?: string; category?: string; page?: number; size?: number }) =>
    http.post<PageData<Record<string, unknown>>>('/api/mat/search', data),
  overview: () => http.get<Record<string, unknown>>('/api/mat/overview'),
};

// ============================ MCP 注册中心 ============================ //

export const mcpRegistryApi = {
  list: () => http.get<Record<string, unknown>>('/api/mcp/registry'),
  create: (data: Record<string, unknown>) => http.post<McpRegistryItem>('/api/mcp/registry', data),
  update: (id: number, data: Record<string, unknown>) =>
    http.put<McpRegistryItem>(`/api/mcp/registry/${id}`, data),
  remove: (id: number) => http.delete<null>(`/api/mcp/registry/${id}`),
  recordCall: (data: Record<string, unknown>) => http.post<unknown>('/api/mcp/registry/calls', data),
  calls: (params?: { serverName?: string; page?: number; size?: number }) =>
    http.get<PageData<McpCallLog>>('/api/mcp/registry/calls', params),
  stats: () => http.get<Record<string, unknown>>('/api/mcp/registry/stats'),
};

// ============================ Agent 集群 ============================ //

export const clusterApi = {
  nodes: (params?: { keyword?: string; agentRole?: string; page?: number; size?: number }) =>
    http.get<PageData<ClusterNode>>('/api/cluster/nodes', params),
  createNode: (data: Record<string, unknown>) => http.post<ClusterNode>('/api/cluster/nodes', data),
  updateNode: (id: number, data: Record<string, unknown>) =>
    http.put<ClusterNode>(`/api/cluster/nodes/${id}`, data),
  removeNode: (id: number) => http.delete<null>(`/api/cluster/nodes/${id}`),
  heartbeat: (nodeCode: string, data?: Record<string, unknown>) =>
    http.post<ClusterNode>(`/api/cluster/nodes/${nodeCode}/heartbeat`, data ?? {}),
  routes: () => http.get<ClusterRoute[]>('/api/cluster/routes'),
  createRoute: (data: Record<string, unknown>) => http.post<ClusterRoute>('/api/cluster/routes', data),
  updateRoute: (id: number, data: Record<string, unknown>) =>
    http.put<ClusterRoute>(`/api/cluster/routes/${id}`, data),
  removeRoute: (id: number) => http.delete<null>(`/api/cluster/routes/${id}`),
  dispatch: (data: { routeKey: string; task?: string }) =>
    http.post<ClusterDispatchResult>('/api/cluster/dispatch', data),
  stats: () => http.get<Record<string, unknown>>('/api/cluster/stats'),
};
