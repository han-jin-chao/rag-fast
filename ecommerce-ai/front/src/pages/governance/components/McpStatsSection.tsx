import type { ReactNode } from 'react';
import { Descriptions } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard, StatCard } from '../../../components/ui';
import { pickArr, pickNum, pickStr } from './mcpMeta';
import type { McpController } from './useMcpController';
import styles from './mcpSections.module.css';

interface McpStatsSectionProps {
  controller: McpController;
}

/** 统计行没有稳定主键，用行号兜底（与旧版一致） */
const INTERNAL_KEY = '__rowKey';

/** 调用统计区块：KPI 概览 + 按服务统计 + 热门工具 + 原始统计 */
export default function McpStatsSection({ controller }: McpStatsSectionProps) {
  const stats = controller.stats;
  const byServer = (stats ? pickArr(stats, ['byServer', 'servers']) : []).map((row, index) => ({
    ...row,
    [INTERNAL_KEY]: `srv-${index}`,
  }));
  const topTools = (stats ? pickArr(stats, ['topTools', 'tools']) : []).map((row, index) => ({
    ...row,
    [INTERNAL_KEY]: `tool-${index}`,
  }));

  const registeredCount = stats
    ? pickNum(stats, ['registeredCount', 'registryCount', 'serverCount', 'total', 'count'])
    : undefined;
  const totalCalls = stats ? pickNum(stats, ['totalCalls', 'calls', 'callCount', 'total']) : undefined;
  const successCount = stats ? pickNum(stats, ['success', 'successCount', 'succeeded']) : undefined;
  const failedCount = stats ? pickNum(stats, ['failed', 'failCount', 'failure']) : undefined;
  const avgLatency = stats
    ? pickNum(stats, ['avgLatencyMs', 'avgMs', 'avgLatency', 'averageLatencyMs'])
    : undefined;

  const kpis = [
    { title: '注册数', value: registeredCount },
    { title: '调用总量', value: totalCalls },
    { title: '成功', value: successCount },
    { title: '失败', value: failedCount },
    { title: '平均耗时(ms)', value: avgLatency },
  ];

  const byServerColumns: ColumnsType<Record<string, unknown>> = [
    { title: '服务', key: 'server', render: (_, row) => pickStr(row, ['serverName', 'server', 'name']) },
    {
      title: '调用',
      key: 'calls',
      width: 110,
      render: (_, row) => pickNum(row, ['calls', 'count', 'total', 'totalCalls']) ?? '-',
    },
    {
      title: '成功',
      key: 'success',
      width: 100,
      render: (_, row) => pickNum(row, ['success', 'successCount', 'succeeded']) ?? '-',
    },
    {
      title: '失败',
      key: 'failed',
      width: 100,
      render: (_, row) => pickNum(row, ['failed', 'failCount', 'failure']) ?? '-',
    },
    {
      title: '平均耗时(ms)',
      key: 'avg',
      width: 140,
      render: (_, row) => pickNum(row, ['avgLatencyMs', 'avgMs', 'avgLatency', 'avg']) ?? '-',
    },
  ];

  const topToolsColumns: ColumnsType<Record<string, unknown>> = [
    { title: '工具', key: 'tool', render: (_, row) => pickStr(row, ['toolName', 'tool', 'name']) },
    {
      title: '调用',
      key: 'calls',
      width: 140,
      render: (_, row) => pickNum(row, ['calls', 'count', 'total', 'totalCalls']) ?? '-',
    },
  ];

  const renderRaw = (): ReactNode =>
    stats ? (
      <SectionCard title="原始统计" description="后端返回的统计明细">
        <Descriptions column={1} size="small" bordered>
          {Object.entries(stats)
            .filter(([key]) => key !== 'byServer' && key !== 'topTools')
            .map(([key, value]) => (
              <Descriptions.Item label={key} key={key}>
                {typeof value === 'object' && value !== null ? JSON.stringify(value) : String(value ?? '-')}
              </Descriptions.Item>
            ))}
        </Descriptions>
      </SectionCard>
    ) : null;

  return (
    <>
      <div className={styles.statGrid}>
        {kpis.map((kpi) => (
          <StatCard
            key={kpi.title}
            label={kpi.title}
            value={kpi.value ?? 0}
            loading={controller.statsLoading}
          />
        ))}
      </div>

      <div className={styles.statsTables}>
        <SectionCard title="按服务统计">
          <DataTable<Record<string, unknown>>
            rowKey={INTERNAL_KEY}
            size="small"
            columns={byServerColumns}
            dataSource={byServer}
            pagination={false}
            emptyText={<EmptyState title="暂无数据" />}
          />
        </SectionCard>
        <SectionCard title="热门工具">
          <DataTable<Record<string, unknown>>
            rowKey={INTERNAL_KEY}
            size="small"
            columns={topToolsColumns}
            dataSource={topTools}
            pagination={false}
            emptyText={<EmptyState title="暂无数据" />}
          />
        </SectionCard>
      </div>

      {renderRaw()}
    </>
  );
}
