// SSE 流式聊天：因为需要 POST + 自定义 Authorization 头，不能用 EventSource，
// 使用 fetch + ReadableStream 手动解析 text/event-stream
import { clearAuthAndRedirect } from '../lib/http';
import type { ChatMode } from './types';

/** SSE 事件类型（与后端契约一致） */
export type ChatStreamEvent =
  | {
      type: 'route';
      mode: 'rag' | 'agent';
      files?: string[];
      reason?: string;
      skillId?: string;
      skillName?: string;
      skillVersion?: string;
      allowedTools?: string[];
    }
  | { type: 'tool'; name: string; args?: string; step?: number; valid?: boolean; reason?: string }
  | { type: 'tool_result'; preview: string }
  | {
      type: 'confirmation_required';
      skillId?: string;
      skillName?: string;
      message: string;
    }
  // 技能执行标识：本轮/本次由哪个企业技能驱动
  | { type: 'skill'; skillId: string; skillName: string; skillVersion: string }
  | { type: 'warn'; message: string }
  | { type: 'delta'; content: string }
  | {
      type: 'done';
      toolCalls?: number;
      actionStats?: { total: number; legal: number; illegal: number; legalRate: number | null };
    }
  // 评测模式：后端记录完本轮轨迹后回传，前端据此支持一键沉淀用例
  | { type: 'eval_trace'; id: number; conversationId: string }
  // 多 Agent 协作：调度/角色起止/工具/告警事件（kind 为原始事件类型）
  | {
      type: 'ma';
      agent?: string;
      kind?: string;
      text?: string;
      next?: string;
      evidence?: number;
      passed?: boolean;
      score?: number;
    }
  | { type: 'error'; message: string };

/** 逐事件解析 SSE 响应，遇到 done/error 主动结束读取 */
export async function readStream(
  response: Response,
  onEvent: (event: ChatStreamEvent) => void
): Promise<void> {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let finished = false;

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex: number;
    while ((sepIndex = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue;
        const jsonText = line.slice(5).trim();
        if (!jsonText) continue;
        try {
          const evt = JSON.parse(jsonText) as ChatStreamEvent;
          onEvent(evt);
          if (evt.type === 'done' || evt.type === 'error') {
            finished = true;
          }
        } catch {
          // 忽略无法解析的数据行
        }
      }
      if (finished) break;
    }
    if (finished) {
      reader.cancel().catch(() => undefined);
      break;
    }
  }
}

/**
 * 发起流式聊天请求，逐事件回调。
 * 通过 AbortController 的 signal 支持"停止"按钮中断。
 */
export async function chatStream(
  params: {
    conversationId: number;
    question: string;
    mode: ChatMode;
    evalMode?: boolean;
    multi?: boolean;
  },
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal
): Promise<void> {
  const token = localStorage.getItem('token');
  const response = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(params),
    signal,
  });

  if (response.status === 401) {
    clearAuthAndRedirect();
    throw new Error('登录已过期，请重新登录');
  }
  if (!response.ok || !response.body) {
    throw new Error(`请求失败（HTTP ${response.status}）`);
  }

  // 持续读取流，按 "\n\n" 分割事件块
  // 收到 done/error 后主动结束读取，避免依赖后端关闭连接——连接稍有延迟
  // 就会导致前端 sending 状态卡死、会话切换被永久阻止
  await readStream(response, onEvent);
}

/**
 * 带附件的流式聊天：multipart 上传，字段 conversationId / question / mode / files。
 * 附件由后端转给 AI 服务解析（文档转文本、图片走视觉模型）后再进入同一 SSE 链路。
 */
export async function chatStreamAttachments(
  params: {
    conversationId: number;
    question: string;
    mode: ChatMode;
    files: File[];
    evalMode?: boolean;
    multi?: boolean;
  },
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal
): Promise<void> {
  const token = localStorage.getItem('token');
  const formData = new FormData();
  formData.append('conversationId', String(params.conversationId));
  formData.append('question', params.question);
  formData.append('mode', params.mode);
  if (params.evalMode) formData.append('evalMode', 'true');
  if (params.multi) formData.append('multi', 'true');
  params.files.forEach((file) => formData.append('files', file));

  const response = await fetch('/api/chat/stream-attachments', {
    method: 'POST',
    headers: {
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: formData,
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