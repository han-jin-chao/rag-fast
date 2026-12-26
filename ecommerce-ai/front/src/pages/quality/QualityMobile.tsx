import { Button, Progress } from 'antd';
import {
  ApiOutlined,
  BugOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { QualityCi, QualityViolation } from '../../api/qualityViz';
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
import { ciColumns, ciTone, pct, useQuality, violationColumns } from './QualityPage';
import styles from './QualityMobile.module.css';

/** 质量门禁看板（移动端）：指标卡纵向堆叠、图表单列、表格改卡片 */
export default function QualityMobile() {
  const { data, loading, error, reload } = useQuality();

  if (loading && !data) {
    return (
      <PageContainer title="质量门禁看板" description="测试、CI 与评测门禁总览" className={styles.page}>
        <SectionCard>
          <div className={styles.loading}>加载中…</div>
        </SectionCard>
      </PageContainer>
    );
  }

  if (error || !data) {
    return (
      <PageContainer title="质量门禁看板" description="测试、CI 与评测门禁总览" className={styles.page}>
        <SectionCard>
          <EmptyState
            title="质量门禁数据加载失败"
            description={error?.message || '接口未返回数据'}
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
    grid: { left: 8, right: 16, top: 24, bottom: 56, containLabel: true },
    xAxis: {
      type: 'category',
      data: failureTaxonomy.map((item) => item.reason),
      axisLabel: { interval: 0, rotate: 30, fontSize: 10 },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        barMaxWidth: 40,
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
        progress: { show: true, width: 12 },
        axisLine: { lineStyle: { width: 12 } },
        axisLabel: { formatter: '{value}' },
        detail: { formatter: '{value}%', fontSize: 20 },
        data: [{ value: pct(evalGate.score) }],
      },
    ],
  };

  const renderCiCard = (r: QualityCi) => (
    <div>
      <div className={styles.rowTitle}>{r.name}</div>
      <div className={styles.rowMeta}>
        <StatusTag tone={ciTone(r.status)}>{r.status || '-'}</StatusTag>
        <span>触发 {r.triggers || '-'}</span>
      </div>
      <div className={styles.rowSub}>{r.file || '-'}</div>
    </div>
  );

  const renderViolationCard = (r: QualityViolation) => (
    <div>
      <div className={styles.rowTitle}>{r.id || '-'}</div>
      <div className={styles.rowMeta}>
        <span>{r.group || '-'}</span>
      </div>
      <div className={styles.rowSub}>{r.reason || '-'}</div>
      <div className={styles.rowMeta}>
        <span>指标值 {r.value == null ? '-' : Number(r.value).toFixed(3)}</span>
        <span>阈值 {r.threshold == null ? '-' : Number(r.threshold).toFixed(3)}</span>
      </div>
    </div>
  );

  return (
    <PageContainer
      title="质量门禁看板"
      description="测试、CI 与评测门禁总览"
      className={styles.page}
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
          刷新
        </Button>
      }
    >
      <div className={styles.kpiGrid}>
        <StatCard label="测试通过率" value={pct(tests.passRate)} unit="%" icon={<CheckCircleOutlined />} />
        <StatCard
          label="评测门禁状态"
          value={gateLabel}
          icon={gatePassed ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
        />
        <StatCard label="CI 流水线数" value={ci.length} icon={<ApiOutlined />} />
        <StatCard label="失败用例数" value={tests.failed} icon={<BugOutlined />} />
      </div>

      <div className={styles.section}>
        <ChartCard title="失败分类" minHeight={260}>
          {failureTaxonomy.length ? (
            <ReactECharts option={failureOption} notMerge style={{ height: 260 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无失败用例" />
            </div>
          )}
        </ChartCard>
      </div>

      <div className={styles.section}>
        <ChartCard title="评测门禁得分" minHeight={240}>
          {evalGate.available ? (
            <ReactECharts option={gaugeOption} notMerge style={{ height: 240 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无评测报告" />
            </div>
          )}
        </ChartCard>
      </div>

      <SectionCard title="测试通过率" className={styles.section}>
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
        className={styles.section}
        extra={<StatusTag tone={gateTone}>门禁 {gateLabel}</StatusTag>}
      >
        <DataTable<QualityCi>
          rowKey="name"
          size="small"
          pagination={false}
          dataSource={ci}
          columns={ciColumns}
          renderMobileCard={renderCiCard}
          emptyText="暂无流水线"
        />
      </SectionCard>

      <SectionCard
        title="门禁违规项"
        className={styles.section}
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
          renderMobileCard={renderViolationCard}
          emptyText="暂无违规项（门禁通过）"
        />
      </SectionCard>
    </PageContainer>
  );
}
