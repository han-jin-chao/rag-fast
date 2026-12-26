import type { StatusTone } from '../../../components/ui';

/** 技能状态 → 语义色 + 文案（全站状态色统一走 StatusTag） */
const SKILL_STATUS_META: Record<string, { tone: StatusTone; label: string }> = {
  active: { tone: 'success', label: '已启用' },
  draft: { tone: 'info', label: '草稿' },
  deprecated: { tone: 'warning', label: '已废弃' },
  disabled: { tone: 'neutral', label: '已停用' },
};

/** 取状态元信息，未知状态回退为中性色并原样展示 */
export function skillStatusMeta(status: string): { tone: StatusTone; label: string } {
  return SKILL_STATUS_META[status] ?? { tone: 'neutral', label: status };
}
