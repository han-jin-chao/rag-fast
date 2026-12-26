import { useEffect, useMemo, useState } from 'react';
import { Button, Select } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getRecentTraces } from '../../api/traceViz';
import type { TraceRecord, TraceSpan } from '../../api/traceViz';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDateTime, formatDuration, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import styles from './TracePage.module.css';

/** 节点标签：名称 + 耗时 / token / 评审结果 */
export function spanLabel(s: TraceSpan): string {
  const parts = [s.name];
  if (s.latencyMs != null) parts.push(`${s.latencyMs}ms`);
  if (s.tokens != null) parts.push(`${s.tokens}tok`);
  if (s.ok != null) parts.push(s.ok ? '通过' : '返工');
  return parts.join(' · ');
}

/** ECharts tree 节点 */
interface TreeNode {
  name: string;
  children?: TreeNode[];
}

/** span 树 → ECharts tree 数据 */
export function toTreeNode(s: TraceSpan): TreeNode {
  return { name: spanLabel(s), children: (s.children ?? []).map(toTreeNode) };
}

/** 遍历 span 树，收集评审结果与 token */
export function collect(s: TraceSpan, acc: { reviews: boolean[]; tokens: number[] }) {
  if (s.name === 'review' && s.ok != null) acc.reviews.push(s.ok);
  if (s.tokens != null) acc.tokens.push(s.tokens);
  (s.children ?? []).forEach((c) => collect(c, acc));
}

/** 由一条轨迹构建 ECharts tree 配置 */
export function buildTreeOption(rec: TraceRecord): EChartsOption {
  return {
    tooltip: { trigger: 'item', triggerOn: 'mousemove' },
    series: [
      {
        type: 'tree',
        data: (rec.spans ?? []).map(toTreeNode),
        top: 24,
        left: 150,
        bottom: 24,
        right: 230,
        symbolSize: 9,
        initialTreeDepth: 3,
        label: { position: 'left', align: 'right', fontSize: 12 },
        leaves: { label: { position: 'right', align: 'left' } },
        emphasis: { focus: 'descendant' },
        expandAndCollapse: true,
        animationDuration: 400,
        lineStyle: { width: 1.6, curveness: 0.5 },
      },
    ],
  } as EChartsOption;
}

/**
 * Agent 轨迹数据加载：桌面与移动端共用同一口径（含 KPI 与调用树）。
 * 网络异常时保留上次数据，与原页面 try/catch 口径一致。
 */
export function useTrace() {
  const { data, loading, reload } = useAsync<TraceRecord[]>(() => getRecentTraces(), []);
  const records = useMemo<TraceRecord[]>(() => data ?? [], [data]);
  const [runId, setRunId] = useState('');

  // 选中项失效（首次加载 / 刷新后旧 runId 不存在）时回落到第一条
  useEffect(() => {
    if (records.length && !records.some((r) => r.runId === runId)) {
      setRunId(records[0].runId);
    }
  }, [records, runId]);

  const selected = useMemo(
    () => records.find((r) => r.runId === runId) ?? records[0],
    [records, runId],
  );

  const kpi = useMemo(() => {
    const durations = records.map((r) => r.durationMs ?? 0).filter((d) => d > 0);
    const acc = { reviews: [] as boolean[], tokens: [] as number[] };
    records.forEach((r) => (r.spans ?? []).forEach((s) => collect(s, acc)));
    const avgDuration = durations.length
      ? durations.reduce((a, b) => a + b, 0) / durations.length
      : 0;
    const passRate = acc.reviews.length
      ? acc.reviews.filter(Boolean).length / acc.reviews.length
      : 0;
    const avgTokens = acc.tokens.length
      ? Math.round(acc.tokens.reduce((a, b) => a + b, 0) / acc.tokens.length)
      : 0;
    return { avgDuration, passRate, avgTokens, reviewCount: acc.reviews.length };
  }, [records]);

  const treeOption = useMemo(() => (selected ? buildTreeOption(selected) : null), [selected]);

  return { records, loading, reload, runId, setRunId, selected, kpi, treeOption };
}

/** Agent 调用轨迹可视化：KPI 卡 + supervisor→service/review/finalize 调用树 + 轨迹明细（桌面端） */
export default function TracePage() {
  const { records, loading, reload, runId, setRunId, selected, kpi, treeOption } = useTrace();

  const columns: ColumnsType<TraceRecord> = [
    { title: 'Run ID', dataIndex: 'runId', key: 'runId', ellipsis: true },
    { title: '问题 / 任务', dataIndex: 'question', key: 'question', ellipsis: true },
    {
      title: '开始时间',
      dataIndex: 'startedAt',
      key: 'startedAt',
      width: 170,
      render: (v: string) => formatDateTime(v),
    },
    {
      title: '总耗时',
      dataIndex: 'durationMs',
      key: 'durationMs',
      width: 110,
      render: (v: number) => formatDuration(v),
    },
    {
      title: '来源',
      dataIndex: 'sample',
      key: 'sample',
      width: 90,
      render: (v: boolean) =>
        v ? <StatusTag tone="warning">样例</StatusTag> : <StatusTag tone="success">真实</StatusTag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 100,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => setRunId(r.runId)}>
          查看
        </Button>
      ),
    },
  ];

  return (
    <PageContainer
      title="Agent 调用轨迹"
      description="supervisor → service / review / finalize 调用树与分步明细"
      extra={
        <span className={styles.headExtra}>
          <span className={styles.count}>最近 {records.length} 条</span>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
            刷新
          </Button>
        </span>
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
        title="调用轨迹树（supervisor → service / review / finalize）"
        className={styles.treeSection}
        extra={
          records.length > 1 ? (
            <Select
              size="small"
              className={styles.runSelect}
              value={selected?.runId}
              onChange={(v: string) => setRunId(v)}
              options={records.map((r) => ({
                value: r.runId,
                label: `${r.runId} · ${(r.question || '').slice(0, 16)}`,
              }))}
            />
          ) : null
        }
      >
        {treeOption ? (
          <ReactECharts option={treeOption} notMerge style={{ height: 360 }} />
        ) : (
          <EmptyState title="暂无轨迹数据" />
        )}
      </SectionCard>

      <SectionCard title="轨迹明细" className={styles.tableSection} flush>
        <DataTable<TraceRecord>
          rowKey="runId"
          size="small"
          loading={loading}
          dataSource={records}
          columns={columns}
          pagination={false}
          onRowClick={(r) => setRunId(r.runId)}
          emptyText="暂无轨迹数据"
        />
      </SectionCard>
    </PageContainer>
  );
}
