// 各业务模块 API，路径与字段严格遵循后端契约
import { clearAuthAndRedirect, http } from '../lib/http';
import type {
  ChatMessage,
  ChatMode,
  ChatEvalTrace,
  Conversation,
  DocumentChunks,
  EvalCase,
  EvalCaseImportResult,
  EvalCaseStats,
  EvalGroupPreset,
  EvalPlan,
  EvalResultItem,
  EvalRun,
  FileItem,
  LoginResult,
  PageData,
  SearchResult,
  Stats,
  TokenDailyPoint,
  TokenOverview,
  TokenQuota,
  TokenStatus,
  TokenSummary,
  TokenUsageRecord,
  MyQuota,
  UserInfo,
  UserItem,
  VectorStats,
} from './types';

/** 认证相关 */
export const authApi = {
  login: (data: { username: string; password: string }) =>
    http.post<LoginResult>('/api/auth/login', data),
  register: (data: { username: string; password: string; nickname: string }) =>
    http.post<null>('/api/auth/register', data),
  logout: () => http.post<null>('/api/auth/logout'),
  me: () => http.get<UserInfo>('/api/auth/me'),
};

/** 会话相关（一个会话 = 一份独立 AI 记忆） */
export const conversationApi = {
  list: () => http.get<Conversation[]>('/api/conversations'),
  create: (data?: { title?: string; mode?: ChatMode }) =>
    http.post<Conversation>('/api/conversations', data ?? {}),
  update: (id: number, data: { title?: string; mode?: ChatMode }) =>
    http.put<Conversation>(`/api/conversations/${id}`, data),
  remove: (id: number) => http.delete<null>(`/api/conversations/${id}`),
  messages: (id: number) =>
    http.get<ChatMessage[]>(`/api/conversations/${id}/messages`),
};

/** 文件相关 */
export const fileApi = {
  upload: (file: File) => http.upload<FileItem>('/api/files', file),
  list: (params: { status?: string; page: number; size: number }) =>
    http.get<PageData<FileItem>>('/api/files', params),
  remove: (id: number) => http.delete<null>(`/api/files/${id}`),
  download: (id: number, fileName: string) =>
    http.download(`/api/files/${id}/download`, fileName),
  /** 预览文件全文纯文本 */
  content: (id: number) =>
    http.get<{ fileName: string; content: string; format: string; truncated: boolean }>(
      `/api/files/${id}/content`,
    ),
  /** 全部已登记文件名：用于识别 AI 回答中的来源文件并生成预览链接 */
  names: () => http.get<string[]>('/api/files/names'),
  /** 检索结果按 fileName 预览全文（不依赖文件登记 id，游离文件也可用） */
  documentContent: (fileName: string) =>
    http.get<{ fileName: string; content: string; format: string; truncated: boolean; source: string }>(
      '/api/search/document-content',
      { file_name: fileName },
    ),
};

/** 审核相关（仅 ADMIN） */
export const auditApi = {
  pending: (params: { page: number; size: number }) =>
    http.get<PageData<FileItem>>('/api/files/pending', params),
  audit: (id: number, data: { approved: boolean; remark?: string }) =>
    http.post<null>(`/api/files/${id}/audit`, data),
};

/** 知识库检索 */
export const searchApi = {
  search: (data: { query: string; mode: ChatMode; scope: 'content' | 'title' }) =>
    http.post<SearchResult[]>('/api/search', data),
};

/** 用户管理（仅 ADMIN） */
export const userApi = {
  list: (params: { page: number; size: number; keyword?: string }) =>
    http.get<PageData<UserItem>>('/api/users', params),
  updateStatus: (id: number, status: 0 | 1) =>
    http.put<null>(`/api/users/${id}/status`, { status }),
  updateRole: (id: number, role: 'USER' | 'ADMIN' | 'REVIEWER') =>
    http.put<null>(`/api/users/${id}/role`, { role }),
  updateDepartment: (id: number, department: string) =>
    http.put<null>(`/api/users/${id}/department`, { department }),
  resetPassword: (id: number, password: string) =>
    http.put<null>(`/api/users/${id}/password`, { password }),
};

/** 统计 */
// --------------------------- 知识库管理（管理员） --------------------------- //

/** 管理端知识库接口：全部文件、向量库清单、删向量、清空向量、触发增量入库 */
export const adminKbApi = {
  files: (params: { status?: string; page: number; size: number }) =>
    http.get<PageData<FileItem>>('/api/admin/kb/files', params),
  vectors: () => http.get<VectorStats>('/api/admin/kb/vectors'),
  /** 某文件的子母索引结构（母块 → 子块），供前端可视化 */
  documentChunks: (fileName: string) =>
    http.get<DocumentChunks>(
      `/api/admin/kb/documents/${encodeURIComponent(fileName)}/chunks`,
    ),
  /** 重建索引：清空全部向量后重新入库，使子母切块/母块关系生效 */
  rebuild: () => http.post<void>('/api/admin/kb/documents/rebuild'),
  deleteVector: (fileName: string) =>
    http.post<void>('/api/admin/kb/vectors/delete', { fileName }),
  clearVectors: () => http.post<void>('/api/admin/kb/vectors/clear'),
  ingest: () => http.post<void>('/api/admin/kb/ingest'),
  ingestStatus: () =>
    http.get<{ running: boolean; lastResult?: string; lastTime?: string }>(
      '/api/admin/kb/ingest-status',
    ),
  /** 把向量库中已有但无记录的存量语料补登到文件管理 */
  syncFiles: () => http.post<number>('/api/admin/kb/sync-files'),
  removeFile: (id: number) => http.delete<void>(`/api/admin/kb/files/${id}`),
};

export const statsApi = {
  get: () => http.get<Stats>('/api/stats'),
};

/** 评测 & 质控（仅 ADMIN） */
export const evalApi = {
  groups: () => http.get<string[]>('/api/eval/groups'),
  /** 分组预设：业务分组用途说明 + 用例数 */
  groupPresets: () => http.get<EvalGroupPreset[]>('/api/eval/group-presets'),
  cases: (params: {
    group?: string;
    keyword?: string;
    source?: string;
    category?: string;
    priority?: string;
    page: number;
    size: number;
  }) => http.get<PageData<EvalCase>>('/api/eval/cases', params),
  createCase: (data: Partial<EvalCase>) => http.post<EvalCase>('/api/eval/cases', data),
  importCases: (cases: Partial<EvalCase>[]) =>
    http.post<EvalCaseImportResult>('/api/eval/cases/import', { cases }),
  caseStats: () => http.get<EvalCaseStats>('/api/eval/case-stats'),
  updateCase: (id: number, data: Partial<EvalCase>) =>
    http.put<EvalCase>(`/api/eval/cases/${id}`, data),
  deleteCase: (id: number) => http.delete<null>(`/api/eval/cases/${id}`),

  runs: (params: { page: number; size: number }) =>
    http.get<PageData<EvalRun>>('/api/eval/runs', params),
  runDetail: (id: number) => http.get<EvalRun>(`/api/eval/runs/${id}`),
  createRun: (data: {
    name?: string;
    mode: ChatMode;
    k?: number;
    group?: string;
    caseIds?: number[];
    planId?: number;
    planName?: string;
  }) => http.post<EvalRun>('/api/eval/runs', data),
  deleteRun: (id: number) => http.delete<null>(`/api/eval/runs/${id}`),

  /** 一键评测：默认参数（deep / k=5），对全部或指定分组启用用例直接发起 */
  quickRun: (group?: string) =>
    http.post<EvalRun>(
      group ? `/api/eval/quick?group=${encodeURIComponent(group)}` : '/api/eval/quick',
      null,
    ),

  score: (
    resultId: number,
    data: { score?: number; errorType?: string; comment?: string },
  ) => http.put<EvalResultItem>(`/api/eval/results/${resultId}/score`, data),

  // ---- 评测方案：保存/复用一组评测参数 ----
  plans: () => http.get<EvalPlan[]>('/api/eval/plans'),
  planDetail: (id: number) => http.get<EvalPlan>(`/api/eval/plans/${id}`),
  createPlan: (data: Partial<EvalPlan> & { caseIds?: number[] }) =>
    http.post<EvalPlan>('/api/eval/plans', data),
  updatePlan: (id: number, data: Partial<EvalPlan> & { caseIds?: number[] }) =>
    http.put<EvalPlan>(`/api/eval/plans/${id}`, data),
  deletePlan: (id: number) => http.delete<null>(`/api/eval/plans/${id}`),
};

/** 对话评测轨迹（所有登录用户）：自动留痕 + 一键沉淀为回归用例 */
export const chatEvalApi = {
  list: (params: { page: number; size: number }) =>
    http.get<PageData<ChatEvalTrace>>('/api/eval/traces', params),
  promote: (data: { traceId: number; groupName?: string; expectedAnswer?: string }) =>
    http.post<{ caseId: number; question: string; groupName: string }>(
      '/api/eval/traces/promote',
      data,
    ),
  remove: (id: number) => http.delete<null>(`/api/eval/traces/${id}`),

  /** 一键评测某个会话（把该会话的评测轨迹跑成批次，仅管理员） */
  evaluateConversation: (id: number) =>
    http.post<EvalRun>(`/api/eval/conversations/${id}/evaluate`, null),
};

/** Token 计量与配额中台 */
export const tokenApi = {
  /** 计量与降本开关 */
  status: () => http.get<TokenStatus>('/api/token/status'),
  /** 管理员总览：全局用量 + 配额清单 */
  overview: (days = 30) => http.get<TokenOverview>('/api/token/overview', { days }),
  /** 用量汇总（管理员可传 userId 查他人） */
  summary: (days = 30, userId?: string) =>
    http.get<TokenSummary>('/api/token/usage/summary', { days, userId }),
  /** 调用明细流水 */
  records: (params: { limit?: number; offset?: number; scene?: string }) =>
    http.get<{ records: TokenUsageRecord[] }>('/api/token/usage/records', params),
  /** 按天用量曲线 */
  daily: (days = 30) => http.get<{ series: TokenDailyPoint[] }>('/api/token/usage/daily', { days }),
  /** 我的配额 */
  myQuota: () => http.get<MyQuota>('/api/quota'),
  /** 全部用户配额（管理员） */
  quotaList: () => http.get<{ quotas: TokenQuota[] }>('/api/admin/quota'),
  /** 管理员分配 / 调整配额 */
  assignQuota: (data: {
    userId: string;
    quota: number;
    username?: string;
    period?: string;
    status?: number;
  }) => http.post<{ quota: TokenQuota; operator: string }>('/api/admin/quota', data),
  /** 管理员把某用户当前周期已用量清零 */
  resetQuota: (userId: string) =>
    http.post<{ userId: string; reset: boolean }>(`/api/admin/quota/${userId}/reset`),
};

/** 运行时配置中心（仅 ADMIN）：页面调整全部可配置参数 */
export const configApi = {
  get: () => http.get<Record<string, any>>('/api/admin/config'),
  update: (patch: Record<string, any>) =>
    http.put<Record<string, any>>('/api/admin/config', patch),
  reset: () => http.delete<Record<string, any>>('/api/admin/config'),
};

/** 多 Agent 协作工作台 */
export const agentApi = {
  graph: () => http.get<Record<string, any>>('/api/agents/graph'),
  runs: (limit = 20) =>
    http.get<Array<Record<string, any>>>('/api/agents/runs', { limit }),
  runDetail: (runId: string) =>
    http.get<Record<string, any>>(`/api/agents/runs/${runId}`),
};

/** 运维监控：健康检查 / 入库进度 / 总览 */
export const opsApi = {
  health: () => http.get<Record<string, any>>('/api/ops/health'),
  ingestProgress: () => http.get<Record<string, any>>('/api/ops/ingest/progress'),
  overview: () => http.get<Record<string, any>>('/api/ops/overview'),
};

/** 评测结果驱动优化（建议/规则/应用/自动开关） */
export const optimizeApi = {
  dashboard: (limit = 50) =>
    http.get<Record<string, any>>('/api/eval/dashboard', { limit }),
  rules: () => http.get<Record<string, any>>('/api/eval/optimize/rules'),
  suggest: (runId?: string) =>
    http.post<Record<string, any>>(
      runId
        ? `/api/eval/optimize/suggest?runId=${encodeURIComponent(runId)}`
        : '/api/eval/optimize/suggest',
      null,
    ),
  apply: (runId: string | undefined, ruleIds: string[]) =>
    http.post<Record<string, any>>('/api/eval/optimize/apply', { run_id: runId, rule_ids: ruleIds }),
  auto: (enabled: boolean, mode: 'suggest' | 'apply') =>
    http.post<Record<string, any>>('/api/eval/optimize/auto', { enabled, mode }),
};

/**
 * 发起多 Agent 协作任务（SSE）。事件类型与 /chat 相同风格：
 * dispatch / agent_start / agent_end / tool / done / error。
 */
export async function agentRunStream(
  params: { task: string; mode: 'fast' | 'deep'; threadId?: string },
  onEvent: (event: Record<string, any>) => void,
  signal: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('token');
  const response = await fetch('/api/agents/run', {
    method: 'POST',
    headers: {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      task: params.task,
      mode: params.mode,
      thread_id: params.threadId ?? '',
    }),
    signal,
  });
  if (response.status === 401) {
    clearAuthAndRedirect();
    throw new Error('登录已过期，请重新登录');
  }
  if (!response.ok || !response.body) {
    throw new Error(`请求失败（HTTP ${response.status}）`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue;
        try {
          const evt = JSON.parse(line.slice(5).trim());
          onEvent(evt);
          if (evt.type === 'done' || evt.type === 'error') {
            reader.cancel().catch(() => undefined);
            return;
          }
        } catch {
          /* 忽略无法解析的行 */
        }
      }
    }
  }
}

/**
 * 人工确认后从断点续跑多 Agent 任务（SSE）。
 * 事件类型与 agentRunStream 相同：dispatch / agent_start / agent_end / done / error。
 */
export async function agentResumeStream(
  threadId: string,
  decision: { action: 'proceed' | 'revise' | 'terminate'; note?: string },
  onEvent: (event: Record<string, any>) => void,
  signal: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('token');
  const response = await fetch(`/api/agents/runs/${encodeURIComponent(threadId)}/resume`, {
    method: 'POST',
    headers: {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ action: decision.action, note: decision.note ?? '' }),
    signal,
  });
  if (response.status === 401) {
    clearAuthAndRedirect();
    throw new Error('登录已过期，请重新登录');
  }
  if (!response.ok || !response.body) {
    throw new Error(`续跑失败（HTTP ${response.status}）`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue;
        try {
          const evt = JSON.parse(line.slice(5).trim());
          onEvent(evt);
          if (evt.type === 'done' || evt.type === 'error') {
            reader.cancel().catch(() => undefined);
            return;
          }
        } catch {
          /* 忽略无法解析的行 */
        }
      }
    }
  }
}