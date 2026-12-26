import { useEffect, useMemo, useState } from 'react';
import { Alert, Button, Select } from 'antd';
import { ApartmentOutlined, ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getRecentTraces } from '../../api/traceViz';
import type { TraceRecentResult, TraceRecord } from '../../api/traceViz';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDateTime, formatDecimal, formatDuration, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import { brand } from '../../theme/tokens';
import styles from './TracePage.module.css';

/* ============================ 纯逻辑（移动页复用） ============================ */

/** 调用树节点：ECharts tree 数据的最小结构 */
export interface TraceTreeNode {
  name: string;
  children?: TraceTreeNode[];
}

/** 由单条轨迹构造 ECharts tree 数据（根为整轮调用，子节点为 agent→model/tool） */
export function buildTraceTree(trace: TraceRecord): TraceTreeNode {
  return {
    name: `${trace.question}（${trace.durationMs}ms）`,
    children: trace.spans.map((span) => ({
      name: span.name,
      children: (span.children || []).map((child) =>
        child.name === 'tool'
          ? {
              name: `tool:${child.tool ?? 'search_meter_kb'} ${child.latencyMs ?? 0}ms ${
                child.ok ? '✓成功' : '✗失败'
              }`,
            }
          : {
              name: `${child.name} ${child.latencyMs ?? 0}ms${
                child.tokens != null ? ` ${child.tokens}tok` : ''
              }`,
            },
      ),
    })),
  };
}

/** 调用树 ECharts 配置（颜色取自设计令牌，禁止硬编码色值） */
export function buildTraceOption(trace?: TraceRecord): EChartsOption {
  return {
    tooltip: { trigger: 'item', triggerOn: 'mousemove' },
    series: [
      {
        type: 'tree',
        data: trace ? [buildTraceTree(trace)] : [],
        top: '10%',
        left: '14%',
        bottom: '10%',
        right: '30%',
        symbol: 'circle',
        symbolSize: 14,
        orient: 'LR',
        expandAndCollapse: false,
        initialTreeDepth: -1,
        label: { position: 'right', verticalAlign: 'middle', align: 'left', fontSize: 12 },
        leaves: {
          label: { position: 'right', verticalAlign: 'middle', align: 'left', fontSize: 12 },
        },
        lineStyle: { color: brand.primaryBorder, width: 1.5 },
        emphasis: { focus: 'descendant' },
      },
    ],
  };
}

/** 分步明细行：单个 model / tool 步骤 */
export interface SpanRow {
  key: string;
  step: string;
  kind: string;
  latency: number | null;
  tokens: number | null;
  tool: string;
  ok?: boolean;
}

/** 分步分组：一段 agent span 及其子步骤（时间线用） */
export interface SpanGroup {
  key: string;
  spanName: string;
  rows: SpanRow[];
}

/** 把轨迹展开为「span → 子步骤」分组；桌面表格与移动时间线共用 */
export function buildSpanGroups(trace?: TraceRecord): SpanGroup[] {
  if (!trace) return [];
  return trace.spans.map((span, si) => ({
    key: String(si),
    spanName: span.name,
    rows: (span.children || []).map((child, ci) => ({
      key: `${si}-${ci}`,
      step: `${si + 1}.${ci + 1}`,
      kind: child.name,
      latency: child.latencyMs ?? null,
      tokens: child.tokens ?? null,
      tool: child.tool ?? '-',
      ok: child.ok,
    })),
  }));
}

/** 轨迹 KPI：平均耗时 / 工具调用成功率 / 平均 token */
export interface TraceKpi {
  avgDur: number;
  toolRate: number;
  avgTokens: number;
}

/** 汇总最近轨迹的 KPI（桌面与移动共用同一口径） */
export function computeTraceKpi(traces: TraceRecord[]): TraceKpi {
  const totalDur = traces.reduce((sum, t) => sum + (t.durationMs || 0), 0);
  const avgDur = traces.length ? Math.round(totalDur / traces.length) : 0;
  let toolTotal = 0;
  let toolOk = 0;
  let tokenTotal = 0;
  let tokenCount = 0;
  traces.forEach((t) =>
    t.spans.forEach((span) =>
      (span.children || []).forEach((c) => {
        if (c.name === 'tool') {
          toolTotal += 1;
          if (c.ok) toolOk += 1;
        }
        if (c.name === 'model' && typeof c.tokens === 'number') {
          tokenTotal += c.tokens;
          tokenCount += 1;
        }
      }),
    ),
  );
  const toolRate = toolTotal ? Math.round((toolOk / toolTotal) * 1000) / 10 : 0;
  const avgTokens = tokenCount ? Math.round(tokenTotal / tokenCount) : 0;
  return { avgDur, toolRate, avgTokens };
}

/* ============================ 页面 ============================ */

/** Agent 调用轨迹可视化（桌面端）：KPI 概览 + agent→model/tool 调用树 + 分步明细 */
export default function TracePage() {
  const { data, loading, error, reload } = useAsync<TraceRecentResult>(() => getRecentTraces(20));
  const [selected, setSelected] = useState(0);

  const traces = data?.traces ?? [];
  const sample = !!data?.sample;
  const current = traces[selected];

  // 数据刷新后回到首条，避免选中下标越界
  useEffect(() => {
    setSelected(0);
  }, [data]);

  const kpi = useMemo(() => computeTraceKpi(traces), [traces]);
  const groups = useMemo(() => buildSpanGroups(current), [current]);
  const spanRows = useMemo(() => groups.flatMap((group) => group.rows), [groups]);
  const treeOption = useMemo(() => buildTraceOption(current), [current]);

  const traceOptions = useMemo(
    () =>
      traces.map((t, i) => ({
        value: i,
        label: `${t.startedAt ? formatDateTime(t.startedAt) : `轨迹 ${i + 1}`} · ${formatDuration(
          t.durationMs,
        )}`,
      })),
    [traces],
  );

  /** 分步明细列（桌面端） */
  const spanColumns: ColumnsType<SpanRow> = [
    { title: '步骤', dataIndex: 'step', width: 80 },
    {
      title: '类型',
      dataIndex: 'kind',
      width: 100,
      render: (v: string) => (
        <StatusTag tone={v === 'tool' ? 'warning' : 'info'} dot={false}>
          {v}
        </StatusTag>
      ),
    },
    {
      title: '耗时',
      dataIndex: 'latency',
      width: 110,
      render: (v: number | null) => (v == null ? '-' : formatDuration(v)),
    },
    {
      title: 'Token',
      dataIndex: 'tokens',
      width: 100,
      render: (v: number | null) => (v == null ? '-' : formatNumber(v)),
    },
    { title: '工具', dataIndex: 'tool', width: 160, render: (v: string) => v || '-' },
    {
      title: '状态',
      dataIndex: 'ok',
      width: 90,
      render: (v: boolean | undefined) => {
        if (v === undefined) return '-';
        return (
          <StatusTag tone={v ? 'success' : 'error'}>{v ? '成功' : '失败'}</StatusTag>
        );
      },
    },
  ];

  return (
    <PageContainer
      title="Agent 调用轨迹"
      description="可视化最近若干次 Agent 调用的 agent → model / tool 调用树，含每步耗时、token 与成功状态。"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        {sample ? (
          <Alert
            type="info"
            showIcon
            message="当前为最近评测 run 生成的样例轨迹（sample=true），接入真实 Agent 埋点后将展示真实调用数据。"
          />
        ) : null}
        {error ? (
          <Alert type="error" showIcon message="轨迹加载失败" description={error.message} />
        ) : null}

        <div className={styles.kpiGrid}>
          <StatCard
            label="平均耗时"
            value={formatNumber(kpi.avgDur)}
            unit="ms"
            footer="最近轨迹的平均整轮耗时"
            loading={loading}
          />
          <StatCard
            label="工具调用成功率"
            value={formatDecimal(kpi.toolRate, 1)}
            unit="%"
            footer="tool 步骤的成功占比"
            loading={loading}
          />
          <StatCard
            label="平均 Token"
            value={formatNumber(kpi.avgTokens)}
            footer="model 步骤的平均 token"
            loading={loading}
          />
        </div>

        <ChartCard
          title={
            <span className={styles.titleWithIcon}>
              <ApartmentOutlined />
              调用树
            </span>
          }
          toolbar={
            traces.length > 0 ? (
              <Select
                className={styles.traceSelect}
                value={selected}
                onChange={setSelected}
                options={traceOptions}
              />
            ) : undefined
          }
          loading={loading}
        >
          {current ? (
            <ReactECharts className={styles.chart} option={treeOption} notMerge />
          ) : (
            <EmptyState
              title="暂无轨迹数据"
              description="触发一次智能问答后，这里会展示最近调用的 agent→model/tool 调用树。"
            />
          )}
        </ChartCard>

        <SectionCard title={`分步明细（${spanRows.length}）`}>
          <DataTable<SpanRow>
            rowKey="key"
            size="small"
            columns={spanColumns}
            dataSource={spanRows}
            pagination={false}
            emptyText="暂无轨迹数据"
          />
        </SectionCard>
      </div>
    </PageContainer>
  );
}
