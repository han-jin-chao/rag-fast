import { useMemo } from 'react';
import { Button } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getBenchmarkResults } from '../../api/benchmarkViz';
import type {
  BenchmarkResults,
  BenchmarkScalingItem,
  BenchmarkSeriesItem,
  BenchmarkSummary,
} from '../../api/benchmarkViz';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDecimal, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import styles from './BenchmarkPage.module.css';

/** 商品查询接口并发梯度：取 POST 成功样本，同并发保留请求数最大者（稳态） */
function buildGradient(series: BenchmarkSeriesItem[]): BenchmarkSeriesItem[] {
  const product = series.filter((s) => s.file.startsWith('product') && s.failed === 0);
  const byConcurrency = new Map<number, BenchmarkSeriesItem>();
  product.forEach((s) => {
    const prev = byConcurrency.get(s.concurrency);
    if (!prev || s.requests > prev.requests) byConcurrency.set(s.concurrency, s);
  });
  return [...byConcurrency.values()].sort((a, b) => a.concurrency - b.concurrency);
}

/**
 * 压测结果数据加载：桌面与移动端共用同一口径，避免两套统计逻辑漂移。
 * 网络异常时保留空数据并回落到空态，与原页面 try/catch 口径一致。
 */
export function useBenchmark() {
  const { data, loading, error, reload } = useAsync<BenchmarkResults>(
    () => getBenchmarkResults(),
    [],
  );
  const series = useMemo<BenchmarkSeriesItem[]>(() => data?.series ?? [], [data]);
  const scaling = useMemo<BenchmarkScalingItem[]>(() => data?.scaling ?? [], [data]);
  const summary: BenchmarkSummary | undefined = data?.summary;
  const gradient = useMemo(() => buildGradient(series), [series]);
  return { data, loading, error, reload, series, scaling, summary, gradient };
}

/** 逐条压测结果列（桌面端） */
export const benchmarkColumns: ColumnsType<BenchmarkSeriesItem> = [
  { title: '结果文件', dataIndex: 'file', key: 'file' },
  { title: '并发', dataIndex: 'concurrency', key: 'concurrency' },
  { title: '请求数', dataIndex: 'requests', key: 'requests' },
  { title: '成功', dataIndex: 'success', key: 'success' },
  {
    title: '失败',
    dataIndex: 'failed',
    key: 'failed',
    render: (v: number) =>
      v > 0 ? <StatusTag tone="error">{v}</StatusTag> : <StatusTag tone="success">0</StatusTag>,
  },
  { title: 'QPS', dataIndex: 'rps', key: 'rps' },
  { title: '平均(ms)', dataIndex: 'avgMs', key: 'avgMs' },
  { title: 'P50(ms)', dataIndex: 'p50', key: 'p50' },
  { title: 'P95(ms)', dataIndex: 'p95', key: 'p95' },
  { title: 'P99(ms)', dataIndex: 'p99', key: 'p99' },
];

/** 压测结果可视化：商品查询接口（纯内存）本机实测看板（桌面端） */
export default function BenchmarkPage() {
  const { data, loading, reload, series, scaling, summary, gradient } = useBenchmark();

  const qpsOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 56, right: 24, top: 32, bottom: 32 },
    xAxis: { type: 'category', name: '并发', data: gradient.map((g) => g.concurrency) },
    yAxis: { type: 'value', name: 'QPS' },
    series: [
      {
        name: 'QPS',
        type: 'line',
        smooth: true,
        symbolSize: 8,
        areaStyle: { opacity: 0.15 },
        data: gradient.map((g) => g.rps),
      },
    ],
  };

  const latencyOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['P50', 'P95', 'P99'] },
    grid: { left: 56, right: 24, top: 40, bottom: 32 },
    xAxis: { type: 'category', name: '并发', data: gradient.map((g) => g.concurrency) },
    yAxis: { type: 'value', name: 'ms' },
    series: [
      { name: 'P50', type: 'line', smooth: true, data: gradient.map((g) => g.p50) },
      { name: 'P95', type: 'line', smooth: true, data: gradient.map((g) => g.p95) },
      { name: 'P99', type: 'line', smooth: true, data: gradient.map((g) => g.p99) },
    ],
  };

  const successRateOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['成功率(%)', '失败数'] },
    grid: { left: 56, right: 56, top: 40, bottom: 64 },
    xAxis: {
      type: 'category',
      data: series.map((s) => s.file),
      axisLabel: { rotate: 40, fontSize: 11 },
    },
    yAxis: [
      { type: 'value', name: '成功率%', min: 0, max: 100 },
      { type: 'value', name: '失败数' },
    ],
    series: [
      {
        name: '成功率(%)',
        type: 'bar',
        data: series.map((s) => Number(((s.success / (s.requests || 1)) * 100).toFixed(1))),
      },
      { name: '失败数', type: 'bar', yAxisIndex: 1, data: series.map((s) => s.failed) },
    ],
  };

  const scalingOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 56, right: 24, top: 32, bottom: 32 },
    xAxis: { type: 'category', name: '客户端进程数', data: scaling.map((s) => s.processes) },
    yAxis: { type: 'value', name: '聚合 QPS' },
    series: [
      {
        name: '聚合 QPS',
        type: 'line',
        smooth: true,
        symbolSize: 8,
        areaStyle: { opacity: 0.15 },
        data: scaling.map((s) => s.rps),
      },
    ],
  };

  const hasData = Boolean(data);

  return (
    <PageContainer
      title="压测结果看板"
      description="商品查询接口压测（纯内存，本机实测）"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      {!hasData && !loading ? (
        <SectionCard>
          <EmptyState
            title="暂无压测数据"
            description="接口 /api/benchmark/results 未返回结果，可稍后刷新重试"
          />
        </SectionCard>
      ) : (
        <>
          <div className={styles.kpiGrid}>
            <StatCard label="峰值 QPS" value={formatDecimal(summary?.maxRps, 2)} loading={loading} />
            <StatCard
              label="最佳 P95"
              value={formatDecimal(summary?.bestP95, 3)}
              unit="ms"
              loading={loading}
            />
            <StatCard
              label="总请求数"
              value={formatNumber(summary?.totalRequests)}
              loading={loading}
            />
          </div>

          <div className={styles.chartRow}>
            <ChartCard title="QPS 随并发变化" minHeight={300}>
              {gradient.length ? (
                <ReactECharts option={qpsOption} notMerge style={{ height: 300 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无商品查询并发数据" />
                </div>
              )}
            </ChartCard>
            <ChartCard title="P50 / P95 / P99 随并发变化" minHeight={300}>
              {gradient.length ? (
                <ReactECharts option={latencyOption} notMerge style={{ height: 300 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无商品查询并发数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <div className={`${styles.chartRow} ${styles.chartRowWide}`}>
            <ChartCard title="成功率 / 失败数" minHeight={320}>
              {series.length ? (
                <ReactECharts option={successRateOption} notMerge style={{ height: 320 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无压测结果" />
                </div>
              )}
            </ChartCard>
            <ChartCard title="客户端进程数扩展（瓶颈定位）" minHeight={320}>
              {scaling.length ? (
                <ReactECharts option={scalingOption} notMerge style={{ height: 320 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无扩展实验数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <SectionCard title="逐条压测结果" className={styles.tableSection} flush>
            <DataTable<BenchmarkSeriesItem>
              rowKey={(r) => r.file}
              size="small"
              pagination={false}
              scroll={{ x: 900 }}
              dataSource={series}
              columns={benchmarkColumns}
              emptyText="暂无压测结果"
            />
          </SectionCard>
        </>
      )}
    </PageContainer>
  );
}
