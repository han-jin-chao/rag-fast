import type { StatusTone } from '../../../components/ui';
import type { McpRegistryItem } from '../../../api/types';

/** 调用日志每页条数（与旧版一致） */
export const LOG_PAGE_SIZE = 10;

/** 传输方式选项 */
export const TRANSPORT_OPTIONS = [
  { label: 'stdio', value: 'stdio' },
  { label: 'streamable_http', value: 'streamable_http' },
];

/** 鉴权方式选项 */
export const AUTH_OPTIONS = [
  { label: 'none', value: 'none' },
  { label: 'bearer', value: 'bearer' },
];

/** 从 Record 中按候选 key 读取数字（容错后端字段命名差异） */
export function pickNum(source: Record<string, unknown>, keys: string[]): number | undefined {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'number') return value;
    if (typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value))) {
      return Number(value);
    }
  }
  return undefined;
}

/** 从 Record 中按候选 key 读取字符串 */
export function pickStr(source: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'string' && value !== '') return value;
    if (typeof value === 'number') return String(value);
  }
  return '-';
}

/** 从 Record 中按候选 key 读取对象数组 */
export function pickArr(source: Record<string, unknown>, keys: string[]): Record<string, unknown>[] {
  for (const key of keys) {
    const value = source[key];
    if (Array.isArray(value)) return value as Record<string, unknown>[];
  }
  return [];
}

/** 服务状态：优先取 status，缺失时按 enabled 兜底 */
export function registryStatus(item: McpRegistryItem): { text: string; tone: StatusTone } {
  const text = item.status ?? (item.enabled === 1 ? 'UP' : 'DOWN');
  const up = text === 'UP' || text === 'ENABLED' || text === 'enabled';
  return { text: text || '-', tone: up ? 'success' : 'error' };
}

/** 鉴权方式 → 语义色（bearer 视为需关注） */
export function authTone(authType?: string): StatusTone {
  return authType === 'bearer' ? 'warning' : 'neutral';
}

/** 调用成功标记 → 语义色 */
export function successTone(success?: number): StatusTone {
  return Number(success) === 1 ? 'success' : 'error';
}
