// 各业务模块 API，路径与字段严格遵循后端契约
import { http } from './request';
import type {
  AgentGraph,
  AgentRun,
  AgentRunEvent,
  AuditLog,
  Conversation,
  DashboardStats,
  EvalCase,
  EvalPlan,
  EvalResult,
  EvalRun,
  EvalTrace,
  FileItem,
  HealthStatus,
  IngestStatus,
  LoginResult,
  MaterialItem,
  McpStatus,
  McpTool,
  Message,
  MyQuota,
  PageData,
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
  product: (data: { model: string }) => http.post<string>('/api/catalog/product', data),
  materials: (params?: Record<string, unknown>) =>
    http.get<MaterialItem[]>('/api/catalog/materials', params),
  searchMaterials: (keyword: string) =>
    http.post<MaterialItem[]>('/api/catalog/materials', { keyword }),
  salesLogs: (params?: Record<string, unknown>) =>
    http.get<PageData<SalesLog>>('/api/catalog/sales-logs', params),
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
