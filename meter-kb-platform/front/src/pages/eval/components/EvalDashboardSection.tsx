import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Modal, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { BugOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { evalApi } from '../../../api';
import type { EvalResultItem, EvalRun } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal, formatDuration } from '../../../lib/format';
import { CHART_TONES, metricLabel } from '../evalShared';
import type { EvalDashboard } from '../evalShared';
import styles from './EvalDashboardSection.module.css';

interface Props {
  dashboard: EvalDashboard | null;
  loading: boolean;
  latestRun: EvalRun | null;
}

/** 质量仪表盘：趋势 / 雷达 / 分组通过率 + Bad Case 复盘 + 最新批次用例得分 */
export default function EvalDashboardSection({ dashboard, loading, latestRun }: Props) {
  const [badCases, setBadCases] = useState<EvalResultItem[]>([]);
  const [badCaseOpen, setBadCaseOpen] = useState(false);
  const [badLoading, setBadLoading] = useState(false);

  const trend = dashboard?.trend ?? [];
  const radar = dashboard?.radar ?? [];
  const latest = dashboard?.latest ?? null;
  const cases: EvalResultItem[] = latest?.cases ?? [];
  const groupsStat = dashboard?.groups ?? {};

  /** 趋势图中出现的指标（去掉 runId/time/passRate 后按出现顺序去重） */
  const trendMetrics = useMemo(() => {
    const keys: string[] = ['passRate'];
    for (const point of trend) {
      for (const k of Object.keys(point)) {
        if (k === 'runId' || k === 'time' || k === 'passRate') continue;
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [trend]);

  /** 趋势折线图配置 */
  const trendOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis' },
      legend: { data: trendMetrics.map(metricLabel), top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: trend.map((p) => String(p.time || '').slice(5, 16)),
      },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: trendMetrics.map((m) => ({
        name: metricLabel(m),
        type: 'line',
        smooth: true,
        connectNulls: true,
        data: trend.map((p) => p[m]),
      })),
    }),
    [trend, trendMetrics],
  );

  /** 指标雷达图配置 */
  const radarOption = useMemo<EChartsOption>(() => {
    const usable = radar.filter((r) => r.avg != null);
    return {
      tooltip: {},
      legend: { data: ['平均', '最低', '最高'], top: 0 },
      radar: {
        indicator: usable.map((r) => ({ name: metricLabel(r.metric), max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar',
          data: [
            { value: usable.map((r) => r.avg), name: '平均' },
            { value: usable.map((r) => r.min), name: '最低' },
            { value: usable.map((r) => r.max), name: '最高' },
          ],
        },
      ],
    };
  }, [radar]);

  /** 分组通过率柱状图配置 */
  const groupOption = useMemo<EChartsOption>(() => {
    const names = Object.keys(groupsStat);
    return {
      tooltip: { trigger: 'axis' },
      grid: { left: 44, right: 20, top: 24, bottom: 28 },
      xAxis: { type: 'category', data: names },
      yAxis: { type: 'value', min: 0, max: 100, name: '%' },
      series: [
        {
          type: 'bar',
          barMaxWidth: 42,
          itemStyle: { color: CHART_TONES.primary, borderRadius: [4, 4, 0, 0] },
          data: names.map((n) => {
            const rate = groupsStat[n]?.passRate;
            return rate == null ? 0 : Math.round(rate * 100);
          }),
        },
      ],
    };
  }, [groupsStat]);

  /** 用例得分表：question + 各指标 + 来源 */
  const caseMetricKeys = useMemo(() => {
    const keys: string[] = [];
    for (const c of cases) {
      for (const k of Object.keys(c.scores || {})) {
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [cases]);

  const caseColumns: ColumnsType<EvalResultItem> = [
    { title: '用例ID', dataIndex: 'caseId', width: 90, render: (v: number | null) => v ?? '-' },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    ...caseMetricKeys.map((k) => ({
      title: metricLabel(k),
      key: `score_${k}`,
      width: 110,
      render: (_: unknown, r: EvalResultItem) => {
        const v = r.scores?.[k];
        return v == null ? '-' : formatDecimal(v, 3);
      },
    })),
    {
      title: '来源',
      key: 'source',
      width: 120,
      render: (_: unknown, r: EvalResultItem) => r.source || r.dataset || r.group || '-',
    },
  ];

  /** 提取最近批次的未通过用例，用于 Bad Case 复盘 */
  const openBadCases = async () => {
    if (!latestRun?.id) {
      message.info('暂无评测批次，请先执行一次评测');
      return;
    }
    setBadLoading(true);
    try {
      const d = await evalApi.runDetail(latestRun.id);
      const failed = (d.results || []).filter((r) => !r.passed);
      setBadCases(failed);
      setBadCaseOpen(true);
      if (failed.length === 0) {
        message.success('最近批次全部通过，没有 Bad Case');
      }
    } finally {
      setBadLoading(false);
    }
  };

  /** 移动端用例得分卡片 */
  const renderCaseCard = (r: EvalResultItem): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{r.question}</div>
        {r.passed === false ? <StatusTag tone="error">未通过</StatusTag> : null}
      </div>
      <div className={styles.cardMeta}>
        用例 #{r.caseId ?? '-'} · {r.source || r.dataset || r.group || '-'}
      </div>
      {caseMetricKeys.length > 0 ? (
        <div className={styles.cardGrid}>
          {caseMetricKeys.map((k) => (
            <div key={k}>
              <div className={styles.fieldLabel}>{metricLabel(k)}</div>
              <div className={styles.fieldValue}>{formatDecimal(r.scores?.[k] ?? null, 3)}</div>
            </div>
          ))}
        </div>
      ) : null}
    </>
  );

  const badCaseColumns: ColumnsType<EvalResultItem> = [
    { title: '问题', dataIndex: 'question', ellipsis: true, width: 240 },
    { title: '分组', dataIndex: 'groupName', width: 100 },
    {
      title: '召回@K',
      dataIndex: 'recallAtK',
      width: 90,
      render: (v: number | null) => formatDecimal(v, 3),
    },
    {
      title: '幻觉率',
      dataIndex: 'hallucinationRate',
      width: 90,
      render: (v: number | null) => formatDecimal(v, 3),
    },
    {
      title: '耗时',
      dataIndex: 'latencyMs',
      width: 90,
      render: (v: number | null) => formatDuration(v),
    },
    { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
    { title: '错误', dataIndex: 'errorMsg', ellipsis: true },
  ];

  return (
    <div className={styles.section}>
      <div className={styles.chartRow}>
        <SectionCard title="指标趋势" description="各指标随批次的变化" flush>
          {trend.length === 0 ? (
            <EmptyState title="暂无评测数据" />
          ) : (
            <ReactECharts className={styles.chart} option={trendOption} notMerge />
          )}
        </SectionCard>
        <SectionCard title="指标雷达" description="平均 / 最低 / 最高" flush>
          {radar.length === 0 ? (
            <EmptyState title="暂无评测数据" />
          ) : (
            <ReactECharts className={styles.chart} option={radarOption} notMerge />
          )}
        </SectionCard>
      </div>

      <SectionCard title="分组通过率" description="按业务分组汇总，定位哪类问题退化" flush>
        {Object.keys(groupsStat).length === 0 ? (
          <EmptyState title="暂无分组数据" />
        ) : (
          <ReactECharts className={styles.chart} option={groupOption} notMerge />
        )}
      </SectionCard>

      <SectionCard
        title="Bad Case 复盘"
        description="从最近一次评测中提取未通过用例，定位召回缺失、答案错误还是引用错误"
        extra={
          <Button
            icon={<BugOutlined />}
            loading={badLoading}
            disabled={!latestRun?.id}
            onClick={() => void openBadCases()}
          >
            提取最近批次未通过用例
          </Button>
        }
      >
        <span className={styles.metaText}>
          修复后可回到「用例集」补充期望召回文档，形成回归基线。
        </span>
      </SectionCard>

      <SectionCard title="最新批次用例得分" description="逐用例指标明细">
        <DataTable<EvalResultItem>
          rowKey="id"
          size="small"
          loading={loading}
          columns={caseColumns}
          dataSource={cases}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          emptyText={<EmptyState title="暂无用例数据" />}
          mobileTitle={(r) => r.question}
          renderMobileCard={renderCaseCard}
        />
      </SectionCard>

      <Modal
        title="Bad Case 复盘（最近批次未通过用例）"
        open={badCaseOpen}
        width={1000}
        footer={null}
        onCancel={() => setBadCaseOpen(false)}
        destroyOnHidden
      >
        <DataTable<EvalResultItem>
          rowKey="id"
          size="small"
          loading={badLoading}
          dataSource={badCases}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          columns={badCaseColumns}
          emptyText={<EmptyState title="最近批次没有未通过用例" />}
        />
      </Modal>
    </div>
  );
}
