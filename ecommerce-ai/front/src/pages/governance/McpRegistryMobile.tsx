import { useState } from 'react';
import { Segmented } from 'antd';
import { PageContainer } from '../../components/ui';
import McpLogsSection from './components/McpLogsSection';
import McpStatsSection from './components/McpStatsSection';
import RegistrySection from './components/RegistrySection';
import { useMcpController } from './components/useMcpController';
import styles from './McpRegistryMobile.module.css';

type SectionKey = 'registry' | 'logs' | 'stats';

const SECTION_OPTIONS = [
  { label: '服务注册', value: 'registry' },
  { label: '调用日志', value: 'logs' },
  { label: '调用统计', value: 'stats' },
];

/** MCP 注册中心（移动端）：分段控件切换区块，列表降级为卡片 */
export default function McpRegistryMobile() {
  const controller = useMcpController();
  const [section, setSection] = useState<SectionKey>('registry');

  return (
    <PageContainer
      title="MCP 注册中心"
      description="服务注册、调用日志与调用统计"
      className={styles.page}
    >
      <Segmented
        className={styles.segmented}
        block
        value={section}
        options={SECTION_OPTIONS}
        onChange={(value) => setSection(value as SectionKey)}
      />
      <div className={styles.body}>
        {section === 'registry' ? <RegistrySection controller={controller} /> : null}
        {section === 'logs' ? <McpLogsSection controller={controller} /> : null}
        {section === 'stats' ? <McpStatsSection controller={controller} /> : null}
      </div>
    </PageContainer>
  );
}
