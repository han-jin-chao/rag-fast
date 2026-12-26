import type { StatusTone } from '../../../components/ui';

/** 每页条数：与旧版知识库 / 检索保持一致 */
export const PAGE_SIZE = 10;

/** 文件状态 → 语义色（状态色统一走 StatusTag，页面不自己配颜色） */
const STATUS_TONE: Record<string, StatusTone> = {
  PENDING: 'warning',
  APPROVED: 'success',
  REJECTED: 'error',
  INGESTED: 'info',
};

/** 文件状态 → 中文文案 */
const STATUS_TEXT: Record<string, string> = {
  PENDING: '待审核',
  APPROVED: '已通过',
  REJECTED: '已驳回',
  INGESTED: '已入库',
};

export function statusTone(status: string): StatusTone {
  return STATUS_TONE[status] ?? 'neutral';
}

export function statusText(status: string): string {
  return STATUS_TEXT[status] ?? status;
}

/** 状态筛选下拉项（'' 表示不过滤） */
export const STATUS_OPTIONS = [
  { label: '全部', value: '' },
  { label: '待审核', value: 'PENDING' },
  { label: '已通过', value: 'APPROVED' },
  { label: '已驳回', value: 'REJECTED' },
  { label: '已入库', value: 'INGESTED' },
];
