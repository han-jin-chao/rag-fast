import { useMemo } from 'react';
import { Button } from 'antd';
import { LineChartOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import { getBenchmarkResults } from '../../api/benchmarkViz';
import type { BenchmarkResults, BenchmarkSeriesItem } from '../../api/benchmarkViz';
import { ChartCard, EmptyState, PageContainer, SectionCard, StatCard } from '../../components/ui';
import { formatDecimal, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import {
  buildLatencyOption,
  buildQpsOption,
  buildSuccessOption,
  successRate,
} from './BenchmarkPage';
import styles from './BenchmarkMobile.module.css';

/* ============================ 结果卡片（表格 → 卡片） ============================ */

interface FieldItem {
  label: string;
  value: string;
}

/** 单条压测结果卡片：文件名为标题，指标以键值对网格铺开 */
function ResultCard({ item }: { item: BenchmarkSeriesItem }) {
  const fields: FieldItem[] = [
    { label: '请求数', value: String(item.requests) },
    { label: '成功', value: item.success == null ? '-' : String(item.success) },
    { label: '失败', value: item.failed == null ? '-' : String(item.failed) },
    { label: '成功率', value: `${successRate(item)}%` },
    { label: 'RPS', value: formatDecimal(item.rps) },
    { label: '平均', value: item.avgMs == null ? '-' : `${formatDecimal(item.avgMs)} ms` },
    { label: 'P50', value: item.p50 == null ? '-' : `${formatDecimal(item.p50)} ms` },
    { label: 'P95', value: item.p95 == null ? '-' : `${formatDecimal(item.p95)} ms` },
    { label: 'P99', value: item.p99 == null ? '-' : `${formatDecimal(item.p99)} ms` },
  ];

  return (
    <div className={styles.resultCard}>
      <div className={styles.resultHeader}>
        <div className={styles.resultFile} title={item.file}>
          {item.file}
        </div>
        <div className={styles.resultConcurrency}>并发 {item.concurrency}</div>
      </div>
      <div className={styles.resultFields}>
        {fields.map((field) => (
          <div key={field.label} className={styles.resultField}>
            <div className={styles.fieldLabel}>{field.label}</div>
            <div className={styles.fieldValue}>{field.value}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ============================ 页面 ============================ */

/** 压测看板（移动端）：指标卡纵向堆叠、图表单列、表格改卡片、触控 ≥44px、无横向滚动 */
export default function BenchmarkMobile() {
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
      description="检索接口压测（fast 模式，本机实测）：不同并发下的吞吐与延迟分位。"
      extra={
        <Button
          className={styles.refreshBtn}
          icon={<ReloadOutlined />}
          onClick={reload}
          loading={loading}
        >
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        <div className={styles.kpiStack}>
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
          {hasData ? (
            <div className={styles.resultList}>
              {series.map((item) => (
                <ResultCard key={item.file} item={item} />
              ))}
            </div>
          ) : (
            <EmptyState title="暂无压测数据" />
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
