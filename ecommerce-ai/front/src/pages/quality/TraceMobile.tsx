import { useMemo } from 'react';
import { Button, Select } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { TraceRecord } from '../../api/traceViz';
import {
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDateTime, formatDuration, formatNumber } from '../../lib/format';
import { toTreeNode, useTrace } from './TracePage';
import styles from './TraceMobile.module.css';

/** Agent 调用轨迹（移动端）：指标卡纵向堆叠、调用树单列、明细改卡片 */
export default function TraceMobile() {
  const { records, loading, reload, runId, setRunId, selected, kpi } = useTrace();

  // 移动端树图收窄左右留白，避免节点被裁切
  const treeOption = useMemo<EChartsOption | null>(() => {
    if (!selected) return null;
    return {
      tooltip: { trigger: 'item', triggerOn: 'mousemove' },
      series: [
        {
          type: 'tree',
          data: (selected.spans ?? []).map(toTreeNode),
          top: 16,
          left: 84,
          bottom: 16,
          right: 108,
          symbolSize: 8,
          initialTreeDepth: 2,
          label: { position: 'left', align: 'right', fontSize: 10 },
          leaves: { label: { position: 'right', align: 'left' } },
          emphasis: { focus: 'descendant' },
          expandAndCollapse: true,
          animationDuration: 400,
          lineStyle: { width: 1.4, curveness: 0.5 },
        },
      ],
    } as EChartsOption;
  }, [selected]);

  const renderCard = (r: TraceRecord) => (
    <div>
      <div className={styles.rowTitle}>{r.question || r.runId}</div>
      <div className={styles.rowMeta}>
        <span>{formatDuration(r.durationMs)}</span>
        <span>{formatDateTime(r.startedAt)}</span>
        {r.sample ? <StatusTag tone="warning">样例</StatusTag> : <StatusTag tone="success">真实</StatusTag>}
      </div>
      <div className={styles.rowSub}>{r.runId}</div>
    </div>
  );

  return (
    <PageContainer
      title="Agent 调用轨迹"
      description="supervisor → service / review / finalize 调用树与明细"
      className={styles.page}
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      <div className={styles.kpiGrid}>
        <StatCard
          label="平均耗时"
          value={kpi.avgDuration ? formatDuration(kpi.avgDuration) : '-'}
          footer="全部轨迹运行耗时均值"
        />
        <StatCard
          label="评审通过率"
          value={kpi.reviewCount ? `${(kpi.passRate * 100).toFixed(0)}%` : '-'}
          footer={`共 ${kpi.reviewCount} 次评审`}
        />
        <StatCard
          label="平均 Token"
          value={kpi.avgTokens ? formatNumber(kpi.avgTokens) : '-'}
          footer="各 Agent 调用 token 均值"
        />
      </div>

      <SectionCard
        title="调用轨迹树"
        className={styles.section}
        extra={
          records.length > 1 ? (
            <Select
              size="small"
              className={styles.runSelect}
              value={selected?.runId}
              onChange={(v: string) => setRunId(v)}
              options={records.map((r) => ({
                value: r.runId,
                label: `${r.runId} · ${(r.question || '').slice(0, 10)}`,
              }))}
            />
          ) : null
        }
      >
        {treeOption ? (
          <ReactECharts option={treeOption} notMerge style={{ height: 320 }} />
        ) : (
          <EmptyState title="暂无轨迹数据" />
        )}
      </SectionCard>

      <SectionCard
        title={`轨迹明细（最近 ${records.length} 条）`}
        className={styles.section}
      >
        <DataTable<TraceRecord>
          rowKey="runId"
          size="small"
          loading={loading}
          dataSource={records}
          columns={[
            { title: 'Run ID', dataIndex: 'runId', key: 'runId' },
            { title: '问题 / 任务', dataIndex: 'question', key: 'question' },
            {
              title: '总耗时',
              dataIndex: 'durationMs',
              key: 'durationMs',
              render: (v: number) => formatDuration(v),
            },
          ]}
          pagination={false}
          onRowClick={(r) => setRunId(r.runId)}
          renderMobileCard={renderCard}
          emptyText="暂无轨迹数据"
        />
      </SectionCard>
    </PageContainer>
  );
}
