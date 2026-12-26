import { useMemo } from 'react';
import { Button, Select, Space, Table } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { RunMetricsCase } from '../../../api/evalViz';
import { ChartCard, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { brand, semantic } from '../../../theme/tokens';
import { formatDecimal } from '../../../lib/format';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './VizSection.module.css';

interface VizSectionProps {
  model: EvalCenterModel;
}

/** 逐用例指标列定义（指标均为 0~1，缺失显示占位） */
const vizColumns: ColumnsType<RunMetricsCase> = [
  {
    title: '用例ID',
    dataIndex: 'id',
    width: 100,
    sorter: (a, b) => String(a.id).localeCompare(String(b.id)),
  },
  {
    title: '分组',
    dataIndex: 'group',
    width: 110,
    sorter: (a, b) => String(a.group).localeCompare(String(b.group)),
  },
  {
    title: 'Recall@K',
    dataIndex: 'recallAtK',
    width: 100,
    sorter: (a, b) => (a.recallAtK ?? -1) - (b.recallAtK ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: 'Hit@K',
    dataIndex: 'hitAtK',
    width: 90,
    sorter: (a, b) => (a.hitAtK ?? -1) - (b.hitAtK ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: 'MRR',
    dataIndex: 'mrr',
    width: 90,
    sorter: (a, b) => (a.mrr ?? -1) - (b.mrr ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: 'Precision@K',
    dataIndex: 'precisionAtK',
    width: 110,
    sorter: (a, b) => (a.precisionAtK ?? -1) - (b.precisionAtK ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: 'ROUGE-L',
    dataIndex: 'rougeL',
    width: 100,
    sorter: (a, b) => (a.rougeL ?? -1) - (b.rougeL ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: 'BLEU',
    dataIndex: 'bleu',
    width: 90,
    sorter: (a, b) => (a.bleu ?? -1) - (b.bleu ?? -1),
    render: (value: number | null) => (value == null ? '-' : formatDecimal(value, 3)),
  },
  {
    title: '通过',
    dataIndex: 'passed',
    width: 90,
    sorter: (a, b) => Number(a.passed) - Number(b.passed),
    render: (passed: boolean) => (
      <StatusTag tone={passed ? 'success' : 'error'}>{passed ? '通过' : '未通过'}</StatusTag>
    ),
  },
];

/** 指标看板：单次评测的雷达 / 分组 / 趋势图与逐用例明细 */
export default function VizSection({ model }: VizSectionProps) {
  const { vizData, vizLoading } = model;

  /** 指标雷达图：Recall@K / Hit@K / MRR / Precision@K / ROUGE-L / 通过率（归一化 0~1） */
  const vizRadarOption = useMemo<EChartsOption>(() => {
    const avg: Record<string, number | null> = vizData?.summary?.avg ?? {};
    const raw: { name: string; value: number | null }[] = [
      { name: 'Recall@K', value: avg.recallAtK ?? null },
      { name: 'Hit@K', value: avg.hitAtK ?? null },
      { name: 'MRR', value: avg.mrr ?? null },
      { name: 'Precision@K', value: avg.precisionAtK ?? null },
      { name: 'ROUGE-L', value: avg.rougeL ?? null },
      { name: '通过率', value: vizData?.summary?.passRate ?? null },
    ];
    const clamp = (value: number | null) =>
      value == null ? 0 : Math.max(0, Math.min(1, Number(value)));
    return {
      color: [brand.primary],
      tooltip: {},
      radar: {
        indicator: raw.map((item) => ({ name: item.name, max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar',
          areaStyle: {},
          data: [{ value: raw.map((item) => clamp(item.value)), name: '指标' }],
        },
      ],
    };
  }, [vizData]);

  /** 分组柱状图：各分组 passRate / avgRecall */
  const vizGroupOption = useMemo<EChartsOption>(() => {
    const groups = vizData?.groups ?? [];
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['通过率', '平均召回'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: { type: 'category', data: groups.map((group) => group.group) },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'bar',
          barMaxWidth: 32,
          itemStyle: { color: brand.primary, borderRadius: [4, 4, 0, 0] },
          data: groups.map((group) => group.passRate ?? 0),
        },
        {
          name: '平均召回',
          type: 'bar',
          barMaxWidth: 32,
          itemStyle: { color: semantic.success, borderRadius: [4, 4, 0, 0] },
          data: groups.map((group) => group.avgRecall ?? 0),
        },
      ],
    };
  }, [vizData]);

  /** 趋势折线图：最近 10 次 run 的 passRate / Recall@K / MRR */
  const vizTrendOption = useMemo<EChartsOption>(() => {
    const trend = vizData?.trend ?? [];
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['通过率', 'Recall@K', 'MRR'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: trend.map((point) => String(point.createdAt || '').slice(5, 16)),
      },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'line',
          smooth: true,
          connectNulls: true,
          itemStyle: { color: brand.primary },
          data: trend.map((point) => point.passRate),
        },
        {
          name: 'Recall@K',
          type: 'line',
          smooth: true,
          connectNulls: true,
          itemStyle: { color: semantic.success },
          data: trend.map((point) => point.recallAtK),
        },
        {
          name: 'MRR',
          type: 'line',
          smooth: true,
          connectNulls: true,
          itemStyle: { color: semantic.warning },
          data: trend.map((point) => point.mrr),
        },
      ],
    };
  }, [vizData]);

  return (
    <div className={styles.stack}>
      <SectionCard
        title="指标看板"
        description="汇总单次评测的雷达指标、分组表现与逐用例明细；趋势取最近 10 次 run。"
        extra={
          <Space wrap>
            <span className={styles.selectorLabel}>评测批次：</span>
            <Select
              className={styles.runSelect}
              value={model.vizRunId}
              onChange={(value) => model.setVizRunId(value)}
              placeholder="选择评测批次"
              options={model.vizRuns.map((run) => ({
                value: run.runId,
                label: `${run.datasetId ?? 'eval'} · ${run.runId}`,
              }))}
            />
            <Button
              icon={<ReloadOutlined />}
              loading={vizLoading}
              onClick={() => model.vizRunId && void model.loadViz(model.vizRunId)}
            >
              刷新
            </Button>
          </Space>
        }
      >
        <div className={styles.hint}>选择评测批次后展示指标明细</div>
      </SectionCard>

      <div className={styles.chartGrid}>
        <ChartCard title="指标雷达（归一化 0~1）" minHeight={300}>
          {vizData ? (
            <ReactECharts option={vizRadarOption} notMerge className={styles.chart} />
          ) : (
            <EmptyState title={vizLoading ? '加载中' : '暂无评测数据'} />
          )}
        </ChartCard>
        <ChartCard title="分组表现" minHeight={300}>
          {vizData && vizData.groups.length > 0 ? (
            <ReactECharts option={vizGroupOption} notMerge className={styles.chart} />
          ) : (
            <EmptyState title="暂无分组数据" />
          )}
        </ChartCard>
      </div>

      <ChartCard title="最近 10 次评测趋势" minHeight={280}>
        {vizData && vizData.trend.length > 0 ? (
          <ReactECharts option={vizTrendOption} notMerge className={styles.chart} />
        ) : (
          <EmptyState title="暂无趋势数据" />
        )}
      </ChartCard>

      <SectionCard title="逐用例指标">
        <Table<RunMetricsCase>
          rowKey="id"
          size="small"
          loading={vizLoading}
          columns={vizColumns}
          dataSource={vizData?.cases ?? []}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 10, showTotal: (total) => `共 ${total} 条` }}
          locale={{ emptyText: <EmptyState title="暂无用例数据" /> }}
        />
      </SectionCard>
    </div>
  );
}
