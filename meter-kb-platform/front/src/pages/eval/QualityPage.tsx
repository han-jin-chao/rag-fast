import { useMemo } from 'react';
import { Button, Progress } from 'antd';
import { BarChartOutlined, DashboardOutlined, ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getQualitySummary } from '../../api/qualityViz';
import type {
  QualityCi,
  QualityFailureItem,
  QualityGateViolation,
  QualitySummary,
} from '../../api/qualityViz';
import {
  ChartCard,
  DataTable,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import { brand, neutral, semantic } from '../../theme/tokens';
import styles from './Quality.module.css';

/* ============================ 派生指标 ============================ */

/** 失败用例数：按失败分类聚合结果求和（复合原因会拆分计数） */
export function countFailedCases(taxonomy: QualityFailureItem[]): number {
  return taxonomy.reduce((sum, item) => sum + item.count, 0);
}

/** CI 状态 → 语义色 */
export function ciTone(status: string): StatusTone {
  if (status === 'passing') return 'success';
  if (status === 'failing') return 'error';
  return 'info';
}

/** CI 状态文案 */
export function ciLabel(status: string): string {
  if (status === 'passing') return '通过';
  if (status === 'failing') return '失败';
  return status;
}

/* ============================ 图表配置（移动页复用） ============================ */

/** 失败分类柱状图 */
export function buildFailureOption(taxonomy: QualityFailureItem[]): EChartsOption {
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 24, top: 24, bottom: 32 },
    xAxis: {
      type: 'category',
      data: taxonomy.map((i) => i.reason),
      axisLabel: { interval: 0, fontSize: 11 },
    },
    yAxis: { type: 'value', minInterval: 1, name: '条' },
    series: [
      {
        type: 'bar',
        barMaxWidth: 48,
        itemStyle: { color: semantic.error, borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: 'top' },
        data: taxonomy.map((i) => i.count),
      },
    ],
  };
}

/** 通过 / 失败 饼图（无失败分类数据时展示） */
export function buildPassFailOption(passed: number, failed: number): EChartsOption {
  return {
    title: {
      text: '通过 / 失败',
      left: 'center',
      top: 6,
      textStyle: { fontSize: 13, fontWeight: 500 },
    },
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 0 },
    series: [
      {
        type: 'pie',
        radius: ['45%', '70%'],
        center: ['50%', '48%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderColor: neutral.bgContainer, borderWidth: 2 },
        label: { show: true, formatter: '{b}\n{c}' },
        data: [
          { value: passed, name: '通过', itemStyle: { color: semantic.success } },
          { value: failed, name: '失败', itemStyle: { color: semantic.error } },
        ],
      },
    ],
  };
}

/** 评测门禁得分仪表盘 */
export function buildGateOption(gateScore: number | null): EChartsOption {
  return {
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 100,
        radius: '94%',
        progress: { show: true, width: 12 },
        axisLine: { lineStyle: { width: 12 } },
        axisTick: { show: false },
        splitLine: { length: 10, distance: 2 },
        axisLabel: { distance: 16, fontSize: 10 },
        pointer: { length: '56%', width: 4 },
        anchor: { show: true, size: 10 },
        title: { fontSize: 12, offsetCenter: [0, '30%'] },
        detail: {
          fontSize: 22,
          offsetCenter: [0, '64%'],
          formatter: (v: number) => `${v}%`,
        },
        data: [
          {
            value: Math.round((gateScore ?? 0) * 100),
            name: gateScore == null ? '暂无评测' : '门禁得分',
          },
        ],
      },
    ],
  };
}

/* ============================ 列定义 ============================ */

/** CI 流水线列（桌面端） */
export const ciColumns: ColumnsType<QualityCi> = [
  { title: '流水线', dataIndex: 'name', width: 140 },
  {
    title: '状态',
    dataIndex: 'status',
    width: 110,
    render: (v: string) => <StatusTag tone={ciTone(v)}>{ciLabel(v)}</StatusTag>,
  },
  { title: '触发条件', dataIndex: 'triggers' },
];

/** 门禁违规项列（桌面端） */
export const violationColumns: ColumnsType<QualityGateViolation> = [
  { title: '指标', dataIndex: 'metric', width: 180 },
  { title: '条件', dataIndex: 'op', width: 80 },
  { title: '阈值', dataIndex: 'threshold', width: 90 },
  {
    title: '实测值',
    dataIndex: 'actual',
    width: 100,
    render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
  },
  {
    title: '权重',
    dataIndex: 'weight',
    width: 80,
    render: (v?: number) => (v == null ? '-' : v),
  },
];

/* ============================ 页面 ============================ */

/** 质量门禁看板（桌面端）：单测 / CI / 评测门禁 / 失败分类一屏总览 */
export default function QualityPage() {
  const { data, loading, reload } = useAsync<QualitySummary>(() => getQualitySummary());

  const tests = data?.tests;
  const gate = data?.evalGate;
  const ci = data?.ci ?? [];
  const taxonomy = data?.failureTaxonomy ?? [];

  const failedCases = useMemo(() => countFailedCases(taxonomy), [taxonomy]);

  const passRatePct = tests ? Math.round(tests.passRate * 100) : 0;
  const gateScore = gate?.score ?? null;
  const gatePassed = Boolean(gate?.passed);

  const failureOption = useMemo(() => buildFailureOption(taxonomy), [taxonomy]);
  const passFailOption = useMemo(
    () => buildPassFailOption(tests?.passed ?? 0, tests?.failed ?? 0),
    [tests],
  );
  const gateOption = useMemo(() => buildGateOption(gateScore), [gateScore]);

  const maxSuite = Math.max(1, ...(tests?.suites ?? []).map((s) => s.count));

  return (
    <PageContainer
      title="质量门禁看板"
      description="单元测试 / CI 流水线 / 评测门禁 / 失败分类四维度质量信号总览。"
      extra={
        <Button icon={<ReloadOutlined />} onClick={reload} loading={loading}>
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        <div className={styles.kpiGrid}>
          <StatCard
            label="测试通过率"
            value={passRatePct}
            unit="%"
            footer={tests ? `${tests.passed}/${tests.total} 通过` : '暂无数据'}
            loading={loading}
          />
          <StatCard
            label="评测门禁状态"
            value={gate ? (gatePassed ? '通过' : '未通过') : '—'}
            footer="最近一次评测 run"
            loading={loading}
          />
          <StatCard
            label="CI 流水线数"
            value={ci.length}
            unit="条"
            footer="GitHub Actions"
            loading={loading}
          />
          <StatCard
            label="失败用例数"
            value={failedCases}
            unit="条"
            footer="评测未通过用例"
            loading={loading}
          />
        </div>

        <div className={styles.chartGrid}>
          <ChartCard
            title={
              <span className={styles.titleWithIcon}>
                <BarChartOutlined />
                失败分类
              </span>
            }
            loading={loading}
          >
            {taxonomy.length === 0 ? (
              <ReactECharts className={styles.chart} option={passFailOption} notMerge />
            ) : (
              <ReactECharts className={styles.chart} option={failureOption} notMerge />
            )}
          </ChartCard>

          <ChartCard
            title={
              <span className={styles.titleWithIcon}>
                <DashboardOutlined />
                评测门禁得分
              </span>
            }
            loading={loading}
          >
            <ReactECharts className={styles.chart} option={gateOption} notMerge />
          </ChartCard>
        </div>

        <div className={styles.chartGrid}>
          <SectionCard title="测试通过率">
            <div className={styles.progressBlock}>
              <Progress
                percent={passRatePct}
                status={passRatePct >= 100 ? 'success' : 'active'}
                strokeColor={brand.primary}
              />
              <div className={styles.suiteList}>
                <div className={styles.suiteName}>测试套件分布</div>
                {(tests?.suites ?? []).map((s) => (
                  <div key={s.name} className={styles.suiteItem}>
                    <div className={styles.suiteHeader}>
                      <span className={styles.suiteName}>{s.name}</span>
                      <span className={styles.suiteCount}>{s.count} 例</span>
                    </div>
                    <Progress
                      percent={Math.round((s.count / maxSuite) * 100)}
                      showInfo={false}
                      size="small"
                      strokeColor={brand.primary}
                    />
                  </div>
                ))}
                {(tests?.suites ?? []).length === 0 && (
                  <div className={styles.suiteCount}>暂无套件数据</div>
                )}
              </div>
            </div>
          </SectionCard>

          <SectionCard title="CI 流水线状态">
            <DataTable<QualityCi>
              rowKey="name"
              size="small"
              loading={loading}
              columns={ciColumns}
              dataSource={ci}
              pagination={false}
              emptyText="暂无流水线"
            />
          </SectionCard>
        </div>

        <SectionCard
          title="评测门禁违规项"
          extra={
            <StatusTag tone={gate ? (gatePassed ? 'success' : 'error') : 'neutral'}>
              {gate ? (gatePassed ? '门禁通过' : `违规 ${gate.violations.length} 项`) : '无评测数据'}
            </StatusTag>
          }
        >
          <DataTable<QualityGateViolation>
            rowKey="metric"
            size="small"
            columns={violationColumns}
            dataSource={gate?.violations ?? []}
            pagination={false}
            emptyText="暂无违规项"
          />
        </SectionCard>
      </div>
    </PageContainer>
  );
}
