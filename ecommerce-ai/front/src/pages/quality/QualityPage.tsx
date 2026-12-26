import { Button, Progress } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ApiOutlined,
  BugOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getQualitySummary } from '../../api/qualityViz';
import type { QualityCi, QualitySummary, QualityViolation } from '../../api/qualityViz';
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
import { useAsync } from '../../lib/useAsync';
import styles from './QualityPage.module.css';

/** 比例转百分数（0-100 的整数） */
export function pct(value?: number | null): number {
  const n = Number(value);
  return Number.isFinite(n) ? Math.round(n * 100) : 0;
}

/** 质量门禁数据加载：桌面与移动端共用同一口径 */
export function useQuality() {
  return useAsync<QualitySummary>(() => getQualitySummary(), []);
}

/** CI 状态 → 语义色 */
export function ciTone(status: string): StatusTone {
  if (status === 'passing') return 'success';
  if (status === 'failing') return 'error';
  return 'neutral';
}

/** CI 流水线列（桌面端） */
export const ciColumns: ColumnsType<QualityCi> = [
  { title: '流水线', dataIndex: 'name', key: 'name' },
  { title: '触发', dataIndex: 'triggers', key: 'triggers' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (status: string) => <StatusTag tone={ciTone(status)}>{status || '-'}</StatusTag>,
  },
  {
    title: '配置文件',
    dataIndex: 'file',
    key: 'file',
    render: (file?: string) => file || '-',
  },
];

/** 门禁违规项列（桌面端） */
export const violationColumns: ColumnsType<QualityViolation> = [
  { title: '用例', dataIndex: 'id', key: 'id', width: 90 },
  { title: '分组', dataIndex: 'group', key: 'group' },
  { title: '失败原因', dataIndex: 'reason', key: 'reason' },
  {
    title: '指标值',
    dataIndex: 'value',
    key: 'value',
    width: 100,
    render: (v?: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
  },
  {
    title: '阈值',
    dataIndex: 'threshold',
    key: 'threshold',
    width: 100,
    render: (v?: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
  },
];

/** 质量门禁看板：测试 / CI / 评测门禁 / 失败分类可视化（桌面端） */
export default function QualityPage() {
  const { data, loading, error, reload } = useQuality();

  if (loading && !data) {
    return (
      <PageContainer title="质量门禁看板" description="测试、CI 流水线、评测门禁与失败分类总览">
        <SectionCard>
          <div className={styles.loading}>加载中…</div>
        </SectionCard>
      </PageContainer>
    );
  }

  if (error || !data) {
    return (
      <PageContainer title="质量门禁看板" description="测试、CI 流水线、评测门禁与失败分类总览">
        <SectionCard>
          <EmptyState
            title="质量门禁数据加载失败"
            description={error?.message || '接口 /api/quality/summary 未返回数据'}
            action={
              <Button icon={<ReloadOutlined />} onClick={reload}>
                重试
              </Button>
            }
          />
        </SectionCard>
      </PageContainer>
    );
  }

  const { tests, ci, evalGate, failureTaxonomy } = data;
  const gatePassed = evalGate.passed === true;
  const gateLabel = !evalGate.available ? '无数据' : gatePassed ? '通过' : '未通过';
  const gateTone: StatusTone = !evalGate.available ? 'neutral' : gatePassed ? 'success' : 'error';

  const failureOption: EChartsOption = {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 16, right: 24, top: 24, bottom: 40, containLabel: true },
    xAxis: {
      type: 'category',
      data: failureTaxonomy.map((item) => item.reason),
      axisLabel: { interval: 0 },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        barMaxWidth: 48,
        data: failureTaxonomy.map((item) => item.count),
        itemStyle: { borderRadius: [4, 4, 0, 0] },
      },
    ],
  };

  const gaugeOption: EChartsOption = {
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 100,
        progress: { show: true, width: 14 },
        axisLine: { lineStyle: { width: 14 } },
        axisLabel: { formatter: '{value}' },
        detail: { formatter: '{value}%', fontSize: 22 },
        data: [{ value: pct(evalGate.score) }],
      },
    ],
  };

  return (
    <PageContainer
      title="质量门禁看板"
      description="测试、CI 流水线、评测门禁与失败分类总览"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      <div className={styles.kpiGrid}>
        <StatCard
          label="测试通过率"
          value={pct(tests.passRate)}
          unit="%"
          icon={<CheckCircleOutlined />}
        />
        <StatCard
          label="评测门禁状态"
          value={gateLabel}
          icon={gatePassed ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
        />
        <StatCard label="CI 流水线数" value={ci.length} icon={<ApiOutlined />} />
        <StatCard label="失败用例数" value={tests.failed} icon={<BugOutlined />} />
      </div>

      <div className={styles.chartRow}>
        <ChartCard title="失败分类" minHeight={280}>
          {failureTaxonomy.length ? (
            <ReactECharts option={failureOption} notMerge style={{ height: 280 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无失败用例" />
            </div>
          )}
        </ChartCard>
        <ChartCard title="评测门禁得分" minHeight={280}>
          {evalGate.available ? (
            <ReactECharts option={gaugeOption} notMerge style={{ height: 280 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无评测报告" />
            </div>
          )}
        </ChartCard>
      </div>

      <div className={styles.chartRow}>
        <SectionCard title="测试通过率">
          <Progress
            type="dashboard"
            percent={pct(tests.passRate)}
            strokeColor={{
              '0%': 'var(--semantic-error)',
              '60%': 'var(--semantic-warning)',
              '100%': 'var(--semantic-success)',
            }}
          />
          <div className={styles.progressNote}>
            {tests.passed}/{tests.total} 通过（{tests.note || '以 CI 为准'}）
          </div>
        </SectionCard>
        <SectionCard
          title="CI 流水线状态"
          extra={<StatusTag tone={gateTone}>门禁 {gateLabel}</StatusTag>}
          flush
        >
          <DataTable<QualityCi>
            rowKey="name"
            size="small"
            pagination={false}
            dataSource={ci}
            columns={ciColumns}
            emptyText="暂无流水线"
          />
        </SectionCard>
      </div>

      <SectionCard
        title="门禁违规项"
        className={styles.tableSection}
        flush
        extra={
          evalGate.runId ? (
            <StatusTag tone="neutral">
              {evalGate.datasetId || 'eval'} · {evalGate.runId}
            </StatusTag>
          ) : null
        }
      >
        <DataTable<QualityViolation>
          rowKey={(row) => `${row.id ?? ''}-${row.reason ?? ''}`}
          size="small"
          pagination={false}
          dataSource={evalGate.violations}
          columns={violationColumns}
          emptyText="暂无违规项（门禁通过）"
        />
      </SectionCard>
    </PageContainer>
  );
}
