import { Alert, Button } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { PageContainer } from '../../components/ui';
import type { LoopGuardConfig } from '../../api/guardViz';
import {
  LoopGuardAlertsSection,
  LoopGuardConfigSection,
  LoopGuardKpiSection,
  LoopGuardSimulateSection,
  useLoopGuardStatus,
} from './components/LoopGuardSections';
import styles from './LoopGuardPage.module.css';

/** 循环防护中心（桌面端）：阈值配置 + 模拟检测 + 最近告警 */
export default function LoopGuardPage() {
  const { status, loading, reload } = useLoopGuardStatus();
  const config: LoopGuardConfig = status?.config ?? {};
  const alerts = status?.recentAlerts ?? [];

  return (
    <PageContainer
      title="循环防护中心"
      description="死循环检测与恢复：步数 / 重复工具 / 重复参数 / 无进展 / 超时 / 上下文溢出六类信号。"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        <Alert
          type="info"
          showIcon
          message="六类检测"
          description="too_many_steps / repeat_tool / repeated_args / no_progress / timeout / context_overflow：critical 直接中断，warn 仅记录并给出恢复建议。"
        />

        <LoopGuardKpiSection config={config} alertCount={alerts.length} loading={loading} />
        <LoopGuardConfigSection config={config} loading={loading} onReload={reload} />
        <LoopGuardSimulateSection />
        <LoopGuardAlertsSection alerts={alerts} loading={loading} onReload={reload} />
      </div>
    </PageContainer>
  );
}
