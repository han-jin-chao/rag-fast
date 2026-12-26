// SSE 流式请求封装：统一使用 fetch + ReadableStream 手动解析，不复用 axios
import { TOKEN_KEY } from '../lib/http';

/** SSE 事件回调集合 */
export interface SseHandlers {
  /** event: token，增量文本 content */
  onToken?: (content: string) => void;
  /** event: tool，工具调用 name / content */
  onTool?: (name: string, content: string) => void;
  /** event: event，其它结构化事件 */
  onEvent?: (payload: unknown) => void;
  /** event: done，最终答案 answer */
  onDone?: (answer: string) => void;
  /** event: error 或网络异常 */
  onError?: (message: string) => void;
}

/** 聊天流式请求参数 */
export interface ChatStreamParams {
  question: string;
  thread_id?: string;
  mode?: string;
  multi?: boolean;
}

/** Agent 协作流式请求参数 */
export interface AgentStreamParams {
  task: string;
  mode?: string;
  threadId?: string;
}

function parseData(raw: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

/** 解析单个 SSE 数据块并按事件类型分发 */
function handleChunk(chunk: string, handlers: SseHandlers): void {
  let event = 'message';
  const dataLines: string[] = [];
  for (const line of chunk.split('\n')) {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (dataLines.length === 0) return;
  const payload = parseData(dataLines.join('\n'));

  switch (event) {
    case 'token': {
      const obj = payload as { content?: string };
      const content = obj?.content ?? (typeof payload === 'string' ? payload : '');
      if (content) handlers.onToken?.(content);
      break;
    }
    case 'tool': {
      const obj = payload as { name?: string; content?: string };
      handlers.onTool?.(obj?.name ?? '', obj?.content ?? '');
      break;
    }
    case 'done': {
      const obj = payload as { answer?: string };
      handlers.onDone?.(obj?.answer ?? '');
      break;
    }
    case 'error': {
      const obj = payload as { message?: string };
      handlers.onError?.(obj?.message ?? '未知错误');
      break;
    }
    default:
      handlers.onEvent?.(payload);
  }
}

/**
 * 发起 SSE 请求并逐块解析。
 * @param url 请求地址
 * @param body JSON 请求体
 * @param handlers 事件回调
 * @param signal 用于中止流的 AbortSignal
 */
export async function readStream(
  url: string,
  body: unknown,
  handlers: SseHandlers,
  signal?: AbortSignal
): Promise<void> {
  const token = localStorage.getItem(TOKEN_KEY);
  let resp: Response;
  try {
    resp = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) return;
    const msg = err instanceof Error ? err.message : '网络异常';
    handlers.onError?.(msg);
    throw err;
  }

  if (!resp.ok) {
    let msg = `请求失败（${resp.status}）`;
    try {
      const data = (await resp.json()) as { message?: string };
      if (data?.message) msg = data.message;
    } catch {
      // 忽略非 JSON 错误体
    }
    handlers.onError?.(msg);
    throw new Error(msg);
  }
  if (!resp.body) {
    handlers.onError?.('响应无数据流');
    throw new Error('响应无数据流');
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  try {
    for (;;) {
      if (signal?.aborted) {
        await reader.cancel();
        return;
      }
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx = buffer.indexOf('\n\n');
      while (idx >= 0) {
        const chunk = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        handleChunk(chunk, handlers);
        idx = buffer.indexOf('\n\n');
      }
    }
    if (buffer.trim()) handleChunk(buffer, handlers);
  } catch (err) {
    if (signal?.aborted) return;
    throw err;
  }
}

/** 智能问答流式请求 POST /api/chat/stream */
export function streamChat(
  params: ChatStreamParams,
  handlers: SseHandlers,
  signal?: AbortSignal
): Promise<void> {
  return readStream('/api/chat/stream', params, handlers, signal);
}

/** Agent 协作流式请求 POST /api/agents/run */
export function streamAgent(
  params: AgentStreamParams,
  handlers: SseHandlers,
  signal?: AbortSignal
): Promise<void> {
  return readStream('/api/agents/run', params, handlers, signal);
}
