// Agent 调用轨迹可视化：独立 axios 实例，baseURL 指向 AI 服务
import axios from 'axios';

const traceClient = axios.create({
  baseURL: '/ai',
  timeout: 30000,
});

/** 调用树叶子节点：model 带 tokens，tool 带 tool 名与成功标记 */
export interface TraceChild {
  name: string;
  latencyMs?: number;
  tokens?: number;
  tool?: string;
  ok?: boolean;
  [key: string]: unknown;
}

/** 一段 span：顶层为 agent，children 为 model / tool 步骤 */
export interface TraceSpan {
  name: string;
  children: TraceChild[];
}

/** 单条 Agent 调用轨迹 */
export interface TraceRecord {
  runId: string;
  question: string;
  startedAt: string;
  durationMs: number;
  sample?: boolean;
  spans: TraceSpan[];
}

/** /trace/recent 返回结构 */
export interface TraceRecentResult {
  traces: TraceRecord[];
  sample: boolean;
  count: number;
}

/** 最近若干次 Agent 调用的轨迹树（无数据时为评测样例，sample=true） */
export async function getRecentTraces(limit = 20): Promise<TraceRecentResult> {
  const { data } = await traceClient.get<TraceRecentResult>('/trace/recent', {
    params: { limit },
  });
  return data;
}