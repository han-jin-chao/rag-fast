import { Button } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { BenchmarkSeriesItem } from '../../api/benchmarkViz';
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
import { benchmarkColumns, useBenchmark } from './BenchmarkPage';
import styles from './BenchmarkMobile.module.css';

/** 压测结果看板（移动端）：指标卡纵向堆叠、图表单列、结果表改卡片 */
export default function BenchmarkMobile() {
  const { data, loading, reload, series, scaling, summary, gradient } = useBenchmark();

  const qpsOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 44, right: 16, top: 32, bottom: 28 },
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
    grid: { left: 44, right: 16, top: 40, bottom: 28 },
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
    grid: { left: 44, right: 44, top: 40, bottom: 72 },
    xAxis: {
      type: 'category',
      data: series.map((s) => s.file),
      axisLabel: { rotate: 45, fontSize: 10 },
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
    grid: { left: 44, right: 16, top: 32, bottom: 28 },
    xAxis: { type: 'category', name: '进程数', data: scaling.map((s) => s.processes) },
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

  const renderCard = (r: BenchmarkSeriesItem) => (
    <div>
      <div className={styles.rowTitle}>{r.file}</div>
      <div className={styles.rowMeta}>
        <span>并发 {r.concurrency}</span>
        <span>QPS {r.rps}</span>
        <span>P95 {r.p95}ms</span>
        {r.failed > 0 ? <StatusTag tone="error">失败 {r.failed}</StatusTag> : null}
      </div>
    </div>
  );

  const hasData = Boolean(data);

  return (
    <PageContainer
      title="压测结果看板"
      description="商品查询接口压测（纯内存，本机实测）"
      className={styles.page}
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      {!hasData && !loading ? (
        <SectionCard>
          <EmptyState title="暂无压测数据" description="接口未返回结果，可稍后刷新重试" />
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

          <div className={styles.section}>
            <ChartCard title="QPS 随并发变化" minHeight={240}>
              {gradient.length ? (
                <ReactECharts option={qpsOption} notMerge style={{ height: 240 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无商品查询并发数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <div className={styles.section}>
            <ChartCard title="P50 / P95 / P99 随并发变化" minHeight={240}>
              {gradient.length ? (
                <ReactECharts option={latencyOption} notMerge style={{ height: 240 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无商品查询并发数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <div className={styles.section}>
            <ChartCard title="成功率 / 失败数" minHeight={260}>
              {series.length ? (
                <ReactECharts option={successRateOption} notMerge style={{ height: 260 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无压测结果" />
                </div>
              )}
            </ChartCard>
          </div>

          <div className={styles.section}>
            <ChartCard title="客户端进程数扩展（瓶颈定位）" minHeight={240}>
              {scaling.length ? (
                <ReactECharts option={scalingOption} notMerge style={{ height: 240 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无扩展实验数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <SectionCard title="逐条压测结果" className={styles.section}>
            <DataTable<BenchmarkSeriesItem>
              rowKey={(r) => r.file}
              size="small"
              pagination={false}
              dataSource={series}
              columns={benchmarkColumns}
              renderMobileCard={renderCard}
              emptyText="暂无压测结果"
            />
          </SectionCard>
        </>
      )}
    </PageContainer>
  );
}
