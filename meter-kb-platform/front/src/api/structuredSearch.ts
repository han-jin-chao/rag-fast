// 结构化检索来源 API：走 Vite/nginx 的 /ai 代理到 AI 服务（8001，路由无 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到后端 */
const ai = axios.create({ baseURL: '/ai', timeout: 30000 });

/** 单个结构化来源（chunk 级） */
export interface StructuredSource {
  /** 命中文件名 */
  file: string;
  /** 节点 id */
  chunk_id: string | null;
  /** 相关性分数（精排 / RRF） */
  score: number | null;
  /** 节点文本前 120 字摘要 */
  snippet: string;
  /** 节点在原文档起始字符偏移 */
  char_start: number | null;
  /** 节点在原文档结束字符偏移 */
  char_end: number | null;
}

/** 结构化检索响应 */
export interface StructuredSearchResponse {
  question: string;
  mode: string;
  answer: string;
  sources: StructuredSource[];
  /** 检索降级（上游 embedding / 精排不可用）时的错误说明 */
  error?: string;
  /** 是否为降级结果：true 表示 sources 为空且不可信 */
  degraded?: boolean;
}

/** 结构化检索：返回带来源元数据的命中片段（不做生成） */
export function structuredSearch(data: {
  question: string;
  mode: 'fast' | 'deep';
  k?: number;
}): Promise<StructuredSearchResponse> {
  return ai.post<StructuredSearchResponse>('/search/structured', data).then((r) => r.data);
}

export default { structuredSearch };