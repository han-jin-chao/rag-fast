import { useMemo } from 'react';
import { Button } from 'antd';
import { LineChartOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getBenchmarkResults } from '../../api/benchmarkViz';
import type { BenchmarkResults, BenchmarkSeriesItem } from '../../api/benchmarkViz';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
} from '../../components/ui';
import { formatDecimal, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import { brand, semantic } from '../../theme/tokens';
import styles from './BenchmarkPage.module.css';

/* ============================ 派生指标 ============================ */

/** 成功率（%），无请求时按 0 处理 */
export function successRate(item: BenchmarkSeriesItem): number {
  if (!item.requests) return 0;
  const success = item.success ?? item.requests - (item.failed ?? 0);
  return Math.round((success / item.requests) * 1000) / 10;
}

/* ============================ 图表配置（移动页复用） ============================ */

/** QPS 随并发变化（折线 + 面积） */
export function buildQpsOption(series: BenchmarkSeriesItem[]): EChartsOption {
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 32, bottom: 36 },
    xAxis: {
      type: 'category',
      name: '并发',
      boundaryGap: false,
      data: series.map((s) => String(s.concurrency)),
    },
    yAxis: { type: 'value', name: 'QPS' },
    series: [
      {
        name: 'QPS',
        type: 'line',
        smooth: true,
        symbolSize: 8,
        areaStyle: {},
        itemStyle: { color: brand.primary },
        data: series.map((s) => s.rps),
      },
    ],
  };
}

/** P50 / P95 / P99 随并发变化（多折线） */
export function buildLatencyOption(series: BenchmarkSeriesItem[]): EChartsOption {
  return {
    tooltip: { trigger: 'axis', valueFormatter: (value) => `${value} ms` },
    legend: { data: ['P50', 'P95', 'P99'], top: 0 },
    grid: { left: 56, right: 20, top: 40, bottom: 36 },
    xAxis: {
      type: 'category',
      name: '并发',
      boundaryGap: false,
      data: series.map((s) => String(s.concurrency)),
    },
    yAxis: { type: 'value', name: 'ms' },
    series: [
      {
        name: 'P50',
        type: 'line',
        smooth: true,
        itemStyle: { color: brand.primary },
        data: series.map((s) => s.p50),
      },
      {
        name: 'P95',
        type: 'line',
        smooth: true,
        itemStyle: { color: brand.primaryHover },
        data: series.map((s) => s.p95),
      },
      {
        name: 'P99',
        type: 'line',
        smooth: true,
        itemStyle: { color: semantic.warning },
        data: series.map((s) => s.p99),
      },
    ],
  };
}

/** 成功率 / 失败数（双 Y 轴柱状图） */
export function buildSuccessOption(series: BenchmarkSeriesItem[]): EChartsOption {
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['成功率', '失败数'], top: 0 },
    grid: { left: 56, right: 56, top: 44, bottom: 64 },
    xAxis: {
      type: 'category',
      data: series.map((s) => s.file),
      axisLabel: { rotate: 28, fontSize: 10 },
    },
    yAxis: [
      { type: 'value', name: '成功率(%)', min: 0, max: 100 },
      { type: 'value', name: '失败数', minInterval: 1 },
    ],
    series: [
      {
        name: '成功率',
        type: 'bar',
        barMaxWidth: 40,
        itemStyle: { color: semantic.success, borderRadius: [4, 4, 0, 0] },
        data: series.map(successRate),
      },
      {
        name: '失败数',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: 24,
        itemStyle: { color: semantic.error, borderRadius: [4, 4, 0, 0] },
        data: series.map((s) => s.failed),
      },
    ],
  };
}

/* ============================ 逐条结果列定义 ============================ */

/** 逐条压测结果列（桌面端） */
const columns: ColumnsType<BenchmarkSeriesItem> = [
  { title: '结果文件', dataIndex: 'file', ellipsis: true, width: 200 },
  { title: '并发', dataIndex: 'concurrency', width: 80 },
  { title: '请求数', dataIndex: 'requests', width: 90 },
  { title: '成功', dataIndex: 'success', width: 80, render: (v: number | null) => v ?? '-' },
  { title: '失败', dataIndex: 'failed', width: 80, render: (v: number | null) => v ?? '-' },
  { title: '成功率', key: 'rate', width: 100, render: (_, r) => `${successRate(r)}%` },
  { title: 'RPS', dataIndex: 'rps', width: 90, render: (v: number | null) => formatDecimal(v) },
  { title: '平均(ms)', dataIndex: 'avgMs', width: 100, render: (v: number | null) => formatDecimal(v) },
  { title: 'P50(ms)', dataIndex: 'p50', width: 100, render: (v: number | null) => formatDecimal(v) },
  { title: 'P95(ms)', dataIndex: 'p95', width: 100, render: (v: number | null) => formatDecimal(v) },
  { title: 'P99(ms)', dataIndex: 'p99', width: 100, render: (v: number | null) => formatDecimal(v) },
];

/* ============================ 页面 ============================ */

/** 压测看板（桌面端）：检索接口压测（fast 模式，本机实测）结果可视化 */
export default function BenchmarkPage() {
  const { data, loading, reload } = useAsync<BenchmarkResults>(() => getBenchmarkResults());

  const series = data?.series ?? [];
  const summary = data?.summary;
  const hasData = series.length > 0;

  const qpsOption = useMemo(() => buildQpsOption(series), [data]);
  const latencyOption = useMemo(() => buildLatencyOption(series), [data]);
  const successOption = useMemo(() => buildSuccessOption(series), [data]);

  return (
    <PageContainer
      title="压测看板"
      description="检索接口压测（fast 模式，本机实测）：对 /search 检索接口施加不同并发，统计吞吐（QPS）与延迟分位（P50/P95/P99），用于评估知识库检索在并发场景下的性能表现。"
      extra={
        <Button icon={<ReloadOutlined />} onClick={reload} loading={loading}>
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        <div className={styles.kpiGrid}>
          <StatCard
            label="峰值 QPS"
            value={summary ? formatDecimal(summary.maxRps) : '-'}
            footer="各并发档位中的最高吞吐"
            loading={loading}
          />
          <StatCard
            label="最佳 P95"
            value={summary ? formatDecimal(summary.bestP95) : '-'}
            unit={summary ? 'ms' : undefined}
            footer="各并发档位中的最低 P95 延迟"
            loading={loading}
          />
          <StatCard
            label="总请求数"
            value={summary ? formatNumber(summary.totalRequests) : '-'}
            footer="全部压测档位累计请求"
            loading={loading}
          />
        </div>

        <ChartCard
          title={
            <span className={styles.titleWithIcon}>
              <LineChartOutlined />
              QPS 随并发变化
            </span>
          }
          loading={loading}
        >
          {hasData ? (
            <ReactECharts className={styles.chart} option={qpsOption} notMerge />
          ) : (
            <EmptyState title="暂无压测数据" />
          )}
        </ChartCard>

        <ChartCard
          title={
            <span className={styles.titleWithIcon}>
              <LineChartOutlined />
              P50 / P95 / P99 随并发变化
            </span>
          }
          loading={loading}
        >
          {hasData ? (
            <ReactECharts className={styles.chart} option={latencyOption} notMerge />
          ) : (
            <EmptyState title="暂无压测数据" />
          )}
        </ChartCard>

        <ChartCard
          title={
            <span className={styles.titleWithIcon}>
              <ThunderboltOutlined />
              成功率 / 失败数
            </span>
          }
          loading={loading}
        >
          {hasData ? (
            <ReactECharts className={styles.chart} option={successOption} notMerge />
          ) : (
            <EmptyState title="暂无压测数据" />
          )}
        </ChartCard>

        <SectionCard title={`逐条压测结果（${series.length}）`}>
          <DataTable<BenchmarkSeriesItem>
            rowKey="file"
            size="small"
            loading={loading}
            columns={columns}
            dataSource={series}
            pagination={false}
            emptyText="暂无压测数据"
          />
        </SectionCard>
      </div>
    </PageContainer>
  );
}
