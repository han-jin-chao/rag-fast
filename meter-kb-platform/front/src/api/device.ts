import request, { http } from '../lib/http';

/** 设备协议 */
export interface DeviceProtocol {
  id: number;
  name: string;
  docName?: string;
  transport: string;
  spec?: string;
  status: string;
  remark?: string;
  createTime?: string;
  updateTime?: string;
}

/** 设备通道 */
export interface DeviceChannel {
  id: number;
  name: string;
  protocolId?: number;
  port: string;
  baudRate: number;
  dataBits: number;
  stopBits: number;
  parity: string;
  timeoutMs: number;
  /** 0 关闭 / 1 打开 */
  status: number;
  simulated: number;
}

/** 协议字段 */
export interface DeviceField {
  name: string;
  label: string;
  offset: number;
  length: number;
  type: string;
  unit?: string;
  desc?: string;
  checksum?: boolean;
  checksumValid?: boolean;
  valueHex?: string;
  valueText?: string;
  defaultValue?: string;
}

/** 组帧结果 */
export interface BuildResult {
  hex: string;
  fields: DeviceField[];
  warnings: string[];
}

/** 解析结果 */
export interface ParseResult {
  fields: DeviceField[];
  errors: string[];
  warnings: string[];
  valid: boolean;
}

/** 测试方案 */
export interface DeviceTestPlan {
  id: number;
  name: string;
  protocolId?: number;
  channelId?: number;
  steps?: string;
  stepCount: number;
  remark?: string;
  createTime?: string;
}

/** 测试步骤 */
export interface DeviceStep {
  name: string;
  params?: Record<string, unknown>;
  waitMs?: number;
  retry?: number;
  timeoutMs?: number;
  assertions?: DeviceAssert[];
}

export interface DeviceAssert {
  field: string;
  op: string;
  value?: string;
}

/** 测试运行批次 */
export interface DeviceTestRun {
  id: number;
  planId?: number;
  planName?: string;
  status: 'RUNNING' | 'DONE' | 'FAILED' | 'STOPPED';
  total: number;
  passed: number;
  failed: number;
  errorMsg?: string;
  startedAt?: string;
  endedAt?: string;
  createTime?: string;
}

/** 步骤执行结果 */
export interface DeviceStepResult {
  id: number;
  runId: number;
  stepIndex: number;
  stepName: string;
  requestHex?: string;
  responseHex?: string;
  passed?: number;
  latencyMs?: number;
  message?: string;
}

/** 端口条目 */
export interface SerialPortItem {
  port: string;
  description: string;
  simulated: boolean;
}

const LONG = { timeout: 180000 };

export const deviceApi = {
  overview: () => http.get<Record<string, number>>('/api/device/overview'),

  // 协议
  protocols: (keyword?: string) =>
    http.get<DeviceProtocol[]>('/api/device/protocols', { keyword }),
  protocol: (id: number) => http.get<DeviceProtocol>(`/api/device/protocols/${id}`),
  protocolFields: (id: number, section: 'request' | 'response') =>
    http.get<{ name: string; endian: string; request: DeviceField[]; response: DeviceField[] }>(
      `/api/device/protocols/${id}/fields`,
      { section },
    ),
  saveProtocol: (body: Partial<DeviceProtocol>, id?: number) =>
    id
      ? http.put<DeviceProtocol>(`/api/device/protocols/${id}`, body)
      : http.post<DeviceProtocol>('/api/device/protocols', body),
  deleteProtocol: (id: number) => http.delete<void>(`/api/device/protocols/${id}`),
  parseProtocol: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request.post<{
      docName: string;
      text: string;
      spec: string | null;
      name: string;
      transport: string;
      endian: string;
      errors: string[];
      warnings: string[];
      rawAdvice?: string;
    }>('/api/device/protocols/parse', fd, LONG);
  },

  // 帧引擎
  buildFrame: (body: { spec?: string; specId?: number; section: string; params?: Record<string, unknown> }) =>
    http.post<BuildResult>('/api/device/frame/build', body),
  parseFrame: (body: { spec?: string; specId?: number; section: string; hex: string }) =>
    http.post<ParseResult>('/api/device/frame/parse', body),
  analyzeFrame: (body: {
    spec?: string;
    specId?: number;
    section: string;
    hex: string;
    question?: string;
  }) =>
    request.post<{
      section: string;
      specName: string;
      fields: DeviceField[];
      errors: string[];
      warnings: string[];
      valid: boolean;
      advice?: string | null;
      diagnostics?: { level: string; message: string; field?: string }[];
      suggestions?: string[];
    }>('/api/device/frame/analyze', body, LONG),

  // 通道
  channels: (keyword?: string) =>
    http.get<DeviceChannel[]>('/api/device/channels', { keyword }),
  saveChannel: (body: Partial<DeviceChannel>, id?: number) =>
    id
      ? http.put<DeviceChannel>(`/api/device/channels/${id}`, body)
      : http.post<DeviceChannel>('/api/device/channels', body),
  deleteChannel: (id: number) => http.delete<void>(`/api/device/channels/${id}`),
  ports: () => http.get<SerialPortItem[]>('/api/device/channels/ports'),
  openChannel: (id: number) => http.post<DeviceChannel>(`/api/device/channels/${id}/open`),
  closeChannel: (id: number) => http.post<DeviceChannel>(`/api/device/channels/${id}/close`),
  sendFrame: (body: {
    channelId: number;
    hex: string;
    timeoutMs?: number;
    section?: string;
  }) =>
    http.post<{
      channelId: number;
      channelName: string;
      requestHex: string;
      responseHex: string;
      latencyMs: number;
      simulated: boolean;
      parsed?: DeviceField[];
      parseErrors?: string[];
      parseWarnings?: string[];
      parseValid?: boolean;
    }>('/api/device/channels/send', body),

  // 方案
  plans: (keyword?: string) =>
    http.get<DeviceTestPlan[]>('/api/device/plans', { keyword }),
  savePlan: (body: Partial<DeviceTestPlan>, id?: number) =>
    id
      ? http.put<DeviceTestPlan>(`/api/device/plans/${id}`, body)
      : http.post<DeviceTestPlan>('/api/device/plans', body),
  deletePlan: (id: number) => http.delete<void>(`/api/device/plans/${id}`),
  suggestPlan: (protocolId: number) =>
    request.post<{
      name: string;
      steps: DeviceStep[];
      advice: string;
    }>('/api/device/plans/suggest', { protocolId }, LONG),
  runPlan: (id: number, body: { channelId?: number; repeat?: number; repeatIntervalMs?: number }) =>
    http.post<DeviceTestRun>(`/api/device/plans/${id}/run`, body),
  planRuns: (id: number, limit = 20) =>
    http.get<DeviceTestRun[]>(`/api/device/plans/${id}/runs`, { limit }),

  // 运行记录
  runs: (planId?: number, limit = 20) =>
    http.get<DeviceTestRun[]>('/api/device/runs', { planId, limit }),
  run: (id: number) => http.get<DeviceTestRun>(`/api/device/runs/${id}`),
  runSteps: (id: number) => http.get<DeviceStepResult[]>(`/api/device/runs/${id}/steps`),
  stopRun: (id: number) => http.post<void>(`/api/device/runs/${id}/stop`),
  /** 断点续跑：从已完成步骤之后继续 */
  resumeRun: (id: number) => http.post<DeviceTestRun>(`/api/device/runs/${id}/resume`),
};
