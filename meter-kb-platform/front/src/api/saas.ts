import { http } from '../lib/http';

/** 渠道类型 */
export type SaasProvider = 'FEISHU' | 'WECHAT_WORK' | 'DINGTALK' | 'GENERIC';

/** SaaS 集成渠道 */
export interface SaasIntegration {
  id: number;
  name: string;
  provider: SaasProvider;
  baseUrl?: string;
  webhookUrl?: string;
  appId?: string;
  appSecret?: string;
  secret?: string;
  receiveId?: string;
  enabled: number;
  /** ONLINE / OFFLINE / UNVERIFIED */
  status?: string;
  lastVerifiedAt?: string;
  remark?: string;
  createTime?: string;
  updateTime?: string;
}

/** 渠道元数据：用于动态渲染配置表单与接入指引 */
export interface SaasProviderMeta {
  code: SaasProvider;
  name: string;
  icon: string;
  description: string;
  fields: {
    name: string;
    label: string;
    type: 'text' | 'password';
    required: boolean;
    placeholder: string;
    tips: string;
  }[];
}

/** 推送记录 */
export interface SaasMessageLog {
  id: number;
  integrationId?: number;
  integrationName?: string;
  provider?: string;
  scene?: string;
  title?: string;
  content?: string;
  status?: 'SUCCESS' | 'FAILED';
  costMs?: number;
  response?: string;
  errorMsg?: string;
  createTime?: string;
}

/** 保存渠道的请求体 */
export interface SaasIntegrationForm {
  name: string;
  provider: SaasProvider;
  baseUrl?: string;
  webhookUrl?: string;
  appId?: string;
  appSecret?: string;
  secret?: string;
  receiveId?: string;
  enabled?: boolean;
  remark?: string;
}

/** 总览指标 */
export interface SaasOverview {
  total: number;
  enabled: number;
  online: number;
  todayPush: number;
  todaySuccess: number;
  todayFailed: number;
  successRate?: number | null;
}

export const saasApi = {
  providers: () => http.get<SaasProviderMeta[]>('/api/saas/providers'),
  overview: () => http.get<SaasOverview>('/api/saas/overview'),
  integrations: () => http.get<{ total: number; items: SaasIntegration[] }>('/api/saas/integrations'),
  logs: (integrationId?: number, limit = 50) =>
    http.get<SaasMessageLog[]>('/api/saas/logs', { integrationId, limit }),

  save: (body: SaasIntegrationForm, id?: number) =>
    id
      ? http.put<SaasIntegration>(`/api/saas/integrations/${id}`, body)
      : http.post<SaasIntegration>('/api/saas/integrations', body),
  remove: (id: number) => http.delete<void>(`/api/saas/integrations/${id}`),
  test: (id: number) => http.post<SaasIntegration>(`/api/saas/integrations/${id}/test`),
  /** 按设备测试运行批次生成报告并推送到全部已启用渠道 */
  pushDeviceReport: (runId: number) =>
    http.post<{
      runId: number;
      targetCount: number;
      successCount: number;
      results: { integrationId: number; integrationName: string; success: boolean; errorMsg?: string }[];
    }>('/api/saas/device-report/' + runId),
  push: (id: number, body: { scene: string; title: string; content: string }) =>
    http.post<{ success: boolean; costMs: number; response?: string; errorMsg?: string }>(
      `/api/saas/integrations/${id}/push`,
      body,
    ),
};
