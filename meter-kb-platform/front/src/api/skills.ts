import { http, clearAuthAndRedirect } from '../lib/http';
import { readStream, type ChatStreamEvent } from './chat';

export interface SkillInputSpec {
  name: string;
  label?: string;
  description?: string;
  type?: string;
  required?: boolean;
}

export interface SkillItem {
  id: string;
  name: string;
  version: string;
  status: 'active' | 'draft' | 'deprecated' | 'disabled';
  category: string;
  description: string;
  owner: string;
  triggers: string[];
  allowed_tools: string[];
  inputs: SkillInputSpec[];
  retrieval: Record<string, unknown>;
  limits: Record<string, unknown>;
  llm: Record<string, unknown>;
  permissions: { roles?: string[]; departments?: string[] };
  valid_from?: string;
  valid_until?: string;
  human_review: { required?: boolean; approver_roles?: string[]; note?: string };
  fallback: { strategy?: 'message' | 'rag' | 'agent'; message?: string };
  usable?: boolean;
  can_confirm?: boolean;
  access_reason?: string;
  examples: string[];
  changelog: Array<Record<string, string>>;
  checksum?: string;
  prompt?: string;
}

export interface SkillListResp {
  items: SkillItem[];
  errors: Array<{ path: string; error: string }>;
  total: number;
}

export interface SkillAuditItem {
  time: string;
  skill_id: string;
  action: string;
  ok: boolean;
  latency_ms: number;
  detail: string;
}

export const skillsApi = {
  list: (status?: string) =>
    http.get<SkillListResp>('/api/skills', status ? { status } : undefined),
  detail: (id: string) => http.get<SkillItem>(`/api/skills/${id}`),
  reload: () =>
    http.post<{ total: number; active: number; errors: unknown[] }>(
      '/api/skills/reload',
    ),
  setStatus: (id: string, status: string) =>
    http.post<SkillItem>(`/api/skills/${id}/status`, { status }),
  audit: (limit = 50) =>
    http.get<{ items: SkillAuditItem[] }>('/api/skills/audit', { limit }),
};

/** 流式执行技能（SSE，事件同聊天：delta / done / error） */
export async function skillRunStream(
  skillId: string,
  inputs: Record<string, string>,
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal,
  confirmed = false,
): Promise<void> {
  const token = localStorage.getItem('token');
  const response = await fetch(`/api/skills/${skillId}/run`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ inputs, confirmed }),
    signal,
  });
  if (response.status === 401) {
    clearAuthAndRedirect();
    throw new Error('登录已过期，请重新登录');
  }
  if (!response.ok || !response.body) {
    throw new Error(`请求失败（HTTP ${response.status}）`);
  }
  await readStream(response, onEvent);
}
