import type { StatusTone } from '../../../components/ui';

/** 考核周期每页条数（与旧版一致） */
export const PERIOD_PAGE_SIZE = 10;

/** 目标列表每页条数（与旧版一致） */
export const TARGET_PAGE_SIZE = 20;

/**
 * 从宽松对象中按候选键取数值。
 * 后端字段命名不确定时容错（旧版 pickNumber 的等价实现）。
 */
export function pickNumber(source: Record<string, unknown>, keys: string[]): number | null {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    if (typeof value === 'string') {
      const parsed = Number(value);
      if (value.trim() !== '' && Number.isFinite(parsed)) return parsed;
    }
  }
  return null;
}

/** 考核周期状态 → 语义色 */
export function periodTone(status?: string): StatusTone {
  return status === 'ACTIVE' ? 'success' : 'neutral';
}

/** 提成核算状态 → 语义色 */
export function commissionTone(status?: string): StatusTone {
  return status === 'DONE' ? 'success' : 'neutral';
}

/** 红线标记 → 语义色（是 = 红） */
export function redLineTone(value?: number): StatusTone {
  return Number(value) === 1 ? 'error' : 'neutral';
}

/** 启用标记 → 语义色 */
export function enabledTone(value?: number): StatusTone {
  return Number(value) === 1 ? 'success' : 'neutral';
}
