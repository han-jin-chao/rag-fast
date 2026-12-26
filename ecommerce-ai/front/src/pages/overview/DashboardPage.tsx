import {
  AuditOutlined,
  FileOutlined,
  MessageOutlined,
  RobotOutlined,
  TeamOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import { Alert } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { mcpApi, opsApi, statsApi, tokenApi } from '../../api';
import type {
  DashboardStats,
  HealthStatus,
  McpStatus,
  McpTool,
  TokenDailyPoint,
} from '../../api/types';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import { formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import styles from './DashboardPage.module.css';

type ComponentRow = NonNullable<HealthStatus['components']>[number];

/** 仪表盘聚合数据：5 路并发结果 */
export interface DashboardData {
  stats: DashboardStats;
  health: HealthStatus | null;
  tools: McpTool[];
  mcpStatus: McpStatus | null;
  daily: TokenDailyPoint[];
}

function num(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

function componentTone(status: string): StatusTone {
  if (status === 'UP' || status === 'OK') return 'success';
  if (status === 'DOWN') return 'error';
  return 'warning';
}

const componentColumns: ColumnsType<ComponentRow> = [
  { title: '组件', dataIndex: 'name', key: 'name' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: string) => <StatusTag tone={componentTone(s)}>{s || '-'}</StatusTag>,
  },
  {
    title: '延迟(ms)',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    render: (v: number | null) => (v == null ? '-' : v),
  },
  { title: '详情', dataIndex: 'detail', key: 'detail' },
];

/**
 * 仪表盘数据加载：5 路并发，任一失败不影响其余（与旧页面 Promise.allSettled 口径一致）。
 * 桌面与移动端共用，避免两套统计口径漂移。
 */
export function useDashboardData() {
  return useAsync<DashboardData>(async () => {
    const [stats, health, tools, mcpStatus, daily] = await Promise.allSettled([
      statsApi.overview(),
      opsApi.health(),
      mcpApi.tools(),
      mcpApi.status(),
      tokenApi.daily({}),
    ]);
    const result: DashboardData = {
      stats: {},
      health: null,
      tools: [],
      mcpStatus: null,
      daily: [],
    };
    if (stats.status === 'fulfilled') result.stats = stats.value;
    if (health.status === 'fulfilled') result.health = health.value;
    if (tools.status === 'fulfilled') result.tools = tools.value;
    if (mcpStatus.status === 'fulfilled') result.mcpStatus = mcpStatus.value;
    if (daily.status === 'fulfilled') result.daily = daily.value;
    return result;
  }, []);
}

/** 仪表盘：平台 KPI + Token 趋势 + 运行状态 + MCP 工具 */
export default function DashboardPage() {
  const { data, loading } = useDashboardData();
  const stats = data?.stats ?? {};
  const health = data?.health ?? null;
  const tools = data?.tools ?? [];
  const mcpStatus = data?.mcpStatus ?? null;
  const daily = data?.daily ?? [];

  const kpis = [
    { title: '用户数', value: num(stats.users ?? stats.userCount), icon: <TeamOutlined /> },
    {
      title: '会话数',
      value: num(stats.conversations ?? stats.conversationCount),
      icon: <MessageOutlined />,
    },
    { title: '文件数', value: num(stats.files ?? stats.fileCount), icon: <FileOutlined /> },
    {
      title: 'Agent 运行数',
      value: num(stats.agentRuns ?? stats.agentRunCount),
      icon: <RobotOutlined />,
    },
    { title: '待审核', value: num(stats.pending ?? stats.pendingFiles), icon: <AuditOutlined /> },
    {
      title: '今日 Token',
      value: num(stats.todayTokens ?? stats.todayToken),
      icon: <ThunderboltOutlined />,
    },
  ];

  const trendOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['总 Token', '输出 Token'] },
    grid: { left: 48, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: daily.map((d) => d.date) },
    yAxis: [{ type: 'value', name: 'Token' }, { type: 'value', name: 'Token' }],
    series: [
      {
        name: '总 Token',
        type: 'line',
        smooth: true,
        areaStyle: { opacity: 0.15 },
        data: daily.map((d) => d.totalTokens),
      },
      {
        name: '输出 Token',
        type: 'bar',
        yAxisIndex: 1,
        data: daily.map((d) => d.outputTokens),
      },
    ],
  };

  return (
    <PageContainer title="仪表盘" description="平台关键指标、Token 用量趋势与运行状态总览">
      <div className={styles.kpiGrid}>
        {kpis.map((k) => (
          <StatCard
            key={k.title}
            label={k.title}
            value={formatNumber(k.value)}
            icon={k.icon}
            loading={loading}
          />
        ))}
      </div>

      <div className={styles.mainGrid}>
        <ChartCard title="Token 用量趋势" loading={loading} minHeight={300}>
          {daily.length ? (
            <ReactECharts option={trendOption} notMerge style={{ height: 300 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无用量数据" description="接入 Token 计量后展示每日用量趋势" />
            </div>
          )}
        </ChartCard>

        <SectionCard
          title="平台运行状态"
          extra={
            health?.status ? (
              <StatusTag tone={health.status === 'UP' ? 'success' : 'error'}>
                {health.status}
              </StatusTag>
            ) : null
          }
        >
          {health?.alerts?.length ? (
            <Alert
              className={styles.healthAlert}
              type="warning"
              showIcon
              message={health.alerts.join('；')}
            />
          ) : null}
          <DataTable<ComponentRow>
            rowKey={(r) => r.name}
            size="small"
            pagination={false}
            dataSource={health?.components ?? []}
            columns={componentColumns}
            loading={loading}
            emptyText="暂无组件状态"
          />
        </SectionCard>
      </div>

      <SectionCard title="MCP 工具" className={styles.stack}>
        {tools.length ? (
          <div className={styles.mcpList}>
            {tools.map((t) => (
              <div className={styles.mcpItem} key={t.name}>
                <div className={styles.mcpInfo}>
                  <div className={styles.mcpName}>{t.name}</div>
                  <div className={styles.mcpDesc}>{t.description || '暂无描述'}</div>
                </div>
                <StatusTag tone={mcpStatus?.connected ? 'success' : 'neutral'}>
                  {mcpStatus?.connected ? '已连接' : '未连接'}
                </StatusTag>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState title="暂无 MCP 工具" />
        )}
      </SectionCard>
    </PageContainer>
  );
}
