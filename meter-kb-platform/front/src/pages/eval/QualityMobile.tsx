import { useMemo } from 'react';
import { Button, Progress } from 'antd';
import { BarChartOutlined, DashboardOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { QualityCi, QualityGateViolation, QualitySummary } from '../../api/qualityViz';
import { getQualitySummary } from '../../api/qualityViz';
import { ChartCard, EmptyState, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import { brand } from '../../theme/tokens';
import {
  buildFailureOption,
  buildGateOption,
  buildPassFailOption,
  ciLabel,
  ciTone,
  countFailedCases,
} from './QualityPage';
import styles from './Quality.module.css';

/* ============================ 卡片（表格 → 卡片） ============================ */

interface FieldItem {
  label: string;
  value: string;
}

/** CI 流水线卡片 */
function CiCard({ item }: { item: QualityCi }) {
  const fields: FieldItem[] = [{ label: '触发条件', value: item.triggers || '-' }];
  return (
    <div className={styles.infoCard}>
      <div className={styles.infoHeader}>
        <div className={styles.infoTitle} title={item.name}>
          {item.name}
        </div>
        <StatusTag tone={ciTone(item.status)}>{ciLabel(item.status)}</StatusTag>
      </div>
      <div className={styles.infoFields}>
        {fields.map((field) => (
          <div key={field.label} className={styles.infoField}>
            <div className={styles.fieldLabel}>{field.label}</div>
            <div className={styles.fieldValue}>{field.value}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

/** 门禁违规项卡片 */
function ViolationCard({ item }: { item: QualityGateViolation }) {
  const fields: FieldItem[] = [
    { label: '条件', value: item.op || '-' },
    { label: '阈值', value: String(item.threshold) },
    { label: '实测值', value: item.actual == null ? '-' : Number(item.actual).toFixed(3) },
    { label: '权重', value: item.weight == null ? '-' : String(item.weight) },
  ];
  return (
    <div className={styles.infoCard}>
      <div className={styles.infoHeader}>
        <div className={styles.infoTitle} title={item.metric}>
          {item.metric}
        </div>
      </div>
      <div className={styles.infoFields}>
        {fields.map((field) => (
          <div key={field.label} className={styles.infoField}>
            <div className={styles.fieldLabel}>{field.label}</div>
            <div className={styles.fieldValue}>{field.value}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ============================ 页面 ============================ */

/** 质量门禁看板（移动端）：指标卡纵向堆叠、图表单列、表格改卡片、触控 ≥44px、无横向滚动 */
export default function QualityMobile() {
  const { data, loading, reload } = useAsync<QualitySummary>(() => getQualitySummary());

  const tests = data?.tests;
  const gate = data?.evalGate;
  const ci = data?.ci ?? [];
  const taxonomy = data?.failureTaxonomy ?? [];
  const violations = gate?.violations ?? [];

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
      <div className={styles.mobilePage}>
        <div className={styles.kpiStack}>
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
          {ci.length > 0 ? (
            <div className={styles.cardList}>
              {ci.map((item) => (
                <CiCard key={item.name} item={item} />
              ))}
            </div>
          ) : (
            <EmptyState title="暂无流水线" />
          )}
        </SectionCard>

        <SectionCard
          title="评测门禁违规项"
          extra={
            <StatusTag tone={gate ? (gatePassed ? 'success' : 'error') : 'neutral'}>
              {gate ? (gatePassed ? '门禁通过' : `违规 ${violations.length} 项`) : '无评测数据'}
            </StatusTag>
          }
        >
          {violations.length > 0 ? (
            <div className={styles.cardList}>
              {violations.map((item) => (
                <ViolationCard key={item.metric} item={item} />
              ))}
            </div>
          ) : (
            <EmptyState title="暂无违规项" />
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
