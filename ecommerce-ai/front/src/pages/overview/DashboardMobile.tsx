import { Alert } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { HealthStatus } from '../../api/types';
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
import { useDashboardData } from './DashboardPage';
import styles from './DashboardMobile.module.css';

type ComponentRow = NonNullable<HealthStatus['components']>[number];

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

/** 仪表盘（移动端）：卡片化指标 + 纵向堆叠区块，无横向滚动 */
export default function DashboardMobile() {
  const { data, loading } = useDashboardData();
  const stats = data?.stats ?? {};
  const health = data?.health ?? null;
  const tools = data?.tools ?? [];
  const mcpStatus = data?.mcpStatus ?? null;
  const daily = data?.daily ?? [];

  const kpis = [
    { title: '用户数', value: num(stats.users ?? stats.userCount), icon: null },
    { title: '会话数', value: num(stats.conversations ?? stats.conversationCount), icon: null },
    { title: '文件数', value: num(stats.files ?? stats.fileCount), icon: null },
    { title: 'Agent 运行数', value: num(stats.agentRuns ?? stats.agentRunCount), icon: null },
    { title: '待审核', value: num(stats.pending ?? stats.pendingFiles), icon: null },
    { title: '今日 Token', value: num(stats.todayTokens ?? stats.todayToken), icon: null },
  ];

  const trendOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['总 Token', '输出 Token'] },
    grid: { left: 40, right: 16, top: 32, bottom: 24 },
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
    <PageContainer title="仪表盘" description="关键指标与运行状态速览" className={styles.page}>
      <div className={styles.kpiGrid}>
        {kpis.map((k) => (
          <StatCard key={k.title} label={k.title} value={formatNumber(k.value)} loading={loading} />
        ))}
      </div>

      <ChartCard title="Token 用量趋势" loading={loading} minHeight={240}>
        {daily.length ? (
          <ReactECharts option={trendOption} notMerge style={{ height: 240 }} />
        ) : (
          <div className={styles.chartEmpty}>
            <EmptyState title="暂无用量数据" />
          </div>
        )}
      </ChartCard>

      <SectionCard
        title="平台运行状态"
        className={styles.section}
        extra={
          health?.status ? (
            <StatusTag tone={health.status === 'UP' ? 'success' : 'error'}>{health.status}</StatusTag>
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

      <SectionCard title="MCP 工具" className={styles.section}>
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
