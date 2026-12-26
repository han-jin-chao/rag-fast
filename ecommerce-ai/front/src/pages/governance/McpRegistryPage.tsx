import { Tabs } from 'antd';
import { PageContainer } from '../../components/ui';
import McpLogsSection from './components/McpLogsSection';
import McpStatsSection from './components/McpStatsSection';
import RegistrySection from './components/RegistrySection';
import { useMcpController } from './components/useMcpController';
import styles from './McpRegistryPage.module.css';

/** MCP 注册中心（桌面端）：服务注册 / 调用日志 / 调用统计 */
export default function McpRegistryPage() {
  const controller = useMcpController();

  const tabItems = [
    { key: 'registry', label: '服务注册', children: <RegistrySection controller={controller} /> },
    { key: 'logs', label: '调用日志', children: <McpLogsSection controller={controller} /> },
    { key: 'stats', label: '调用统计', children: <McpStatsSection controller={controller} /> },
  ];

  return (
    <PageContainer
      title="MCP 注册中心"
      description="注册与管理的 MCP 服务清单，查看调用日志与调用统计"
    >
      <div className={styles.page}>
        <Tabs items={tabItems} />
      </div>
    </PageContainer>
  );
}
