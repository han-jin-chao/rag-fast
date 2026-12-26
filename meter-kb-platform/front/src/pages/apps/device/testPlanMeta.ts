import type { StatusTone } from '../../../components/ui';
import type { DeviceTestRun } from '../../../api/device';

/** 运行批次状态 → 语义色 + 文案 */
export const RUN_STATUS_META: Record<DeviceTestRun['status'], { tone: StatusTone; label: string }> = {
  RUNNING: { tone: 'info', label: '运行中' },
  DONE: { tone: 'success', label: '已完成' },
  FAILED: { tone: 'error', label: '失败' },
  STOPPED: { tone: 'neutral', label: '已停止' },
};

/** 取批次状态元信息，未知状态回退为中性色 */
export function runStatusMeta(status: DeviceTestRun['status']): { tone: StatusTone; label: string } {
  return RUN_STATUS_META[status] ?? { tone: 'neutral', label: status };
}
