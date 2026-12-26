import { useState } from 'react';
import { Alert } from 'antd';
import type { LoopGuardConfig } from '../../api/guardViz';
import { PageContainer } from '../../components/ui';
import {
  LoopGuardAlertsSection,
  LoopGuardConfigSection,
  LoopGuardKpiSection,
  LoopGuardSimulateSection,
  useLoopGuardStatus,
} from './components/LoopGuardSections';
import styles from './LoopGuardMobile.module.css';

type LoopGuardTab = 'config' | 'simulate' | 'alerts';

const TABS: { key: LoopGuardTab; label: string }[] = [
  { key: 'config', label: '阈值配置' },
  { key: 'simulate', label: '模拟检测' },
  { key: 'alerts', label: '最近告警' },
];

/** 循环防护中心（移动端）：分段控件切换配置 / 模拟 / 告警，触控 ≥44px、无横向滚动 */
export default function LoopGuardMobile() {
  const [tab, setTab] = useState<LoopGuardTab>('config');
  const { status, loading, reload } = useLoopGuardStatus();
  const config: LoopGuardConfig = status?.config ?? {};
  const alerts = status?.recentAlerts ?? [];

  return (
    <PageContainer
      title="循环防护中心"
      description="死循环检测与恢复：步数 / 重复工具 / 重复参数 / 无进展 / 超时 / 上下文溢出六类信号。"
    >
      <div className={styles.page}>
        <Alert
          type="info"
          showIcon
          message="六类检测"
          description="critical 直接中断，warn 仅记录并给出恢复建议。"
        />

        <LoopGuardKpiSection config={config} alertCount={alerts.length} loading={loading} />

        <div className={styles.segmented} role="tablist">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={tab === item.key}
              className={[styles.segment, tab === item.key ? styles.segmentActive : '']
                .filter(Boolean)
                .join(' ')}
              onClick={() => setTab(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>

        {/* 三个区块常驻挂载（仅切换显隐），保留各自内部状态 */}
        <div className={tab === 'config' ? styles.pane : styles.paneHidden}>
          <LoopGuardConfigSection config={config} loading={loading} onReload={reload} />
        </div>
        <div className={tab === 'simulate' ? styles.pane : styles.paneHidden}>
          <LoopGuardSimulateSection />
        </div>
        <div className={tab === 'alerts' ? styles.pane : styles.paneHidden}>
          <LoopGuardAlertsSection alerts={alerts} loading={loading} onReload={reload} />
        </div>
      </div>
    </PageContainer>
  );
}
