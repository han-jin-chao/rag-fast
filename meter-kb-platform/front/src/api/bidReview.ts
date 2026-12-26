// 投标文件 / 技术规范书合规审核：multipart 上传 + SSE 流式报告
import { clearAuthAndRedirect } from '../lib/http';
import { readStream, type ChatStreamEvent } from './chat';

export async function bidReviewStream(
  file: File,
  requirements: string,
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal,
  confirmed = false,
): Promise<void> {
  const token = localStorage.getItem('token');
  const formData = new FormData();
  formData.append('file', file);
  formData.append('requirements', requirements);
  formData.append('confirmed', String(confirmed));

  const response = await fetch('/api/bid-review/stream', {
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
