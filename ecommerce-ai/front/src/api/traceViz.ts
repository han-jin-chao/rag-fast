// Agent 调用轨迹可视化 API
// 独立 axios 实例：baseURL='/ai' 指向 AI 服务（FastAPI，端口 8002）
import axios from 'axios';

/** 调用树节点：supervisor 及其子调用（service / review / finalize …） */
export interface TraceSpan {
  name: string;
  latencyMs?: number;
  tokens?: number;
  /** 仅评审节点：是否通过 */
  ok?: boolean;
  children?: TraceSpan[];
}

/** 一次多 Agent 运行的调用轨迹树 */
export interface TraceRecord {
  runId: string;
  question?: string;
  startedAt?: string;
  durationMs?: number;
  /** 无真实数据时后端返回样例轨迹，该标记为 true */
  sample?: boolean;
  spans?: TraceSpan[];
}

const traceAxios = axios.create({
  baseURL: '/ai/api',
  timeout: 15000,
});

/** 获取最近 agent 调用轨迹树（无真实数据时后端返回样例，sample=true） */
export async function getRecentTraces(): Promise<TraceRecord[]> {
  const { data } = await traceAxios.get<TraceRecord[]>('/trace/recent');
  return data;
}

/** 写入一条真实轨迹（供运行时 / 调试调用） */
export async function recordTrace(record: TraceRecord): Promise<{ ok: boolean; runId: string }> {
  const { data } = await traceAxios.post<{ ok: boolean; runId: string }>('/trace/record', record);
  return data;
}