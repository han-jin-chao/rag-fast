import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Select, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getRunMetrics, listRuns } from '../../../api/evalViz';
import type { RagasRunBrief, RunMetrics, RunMetricsCase } from '../../../api/evalViz';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import { CHART_TONES } from '../evalShared';
import styles from './EvalMetricsSection.module.css';

/** 指标看板：汇总单次评测的雷达指标、分组表现、趋势与逐用例明细 */
export default function EvalMetricsSection() {
  const [vizRuns, setVizRuns] = useState<RagasRunBrief[]>([]);
  const [vizRunId, setVizRunId] = useState<string | undefined>(undefined);
  const [vizData, setVizData] = useState<RunMetrics | null>(null);
  const [vizLoading, setVizLoading] = useState(false);

  /** 拉取单次评测的图表指标 */
  const loadViz = useCallback(async (runId: string) => {
    setVizLoading(true);
    try {
      setVizData(await getRunMetrics(runId));
    } catch {
      setVizData(null);
    } finally {
      setVizLoading(false);
    }
  }, []);

  /** 拉取评测历史，默认选中最近一次 */
  const loadVizRuns = useCallback(async () => {
    try {
      const rs = await listRuns(50);
      setVizRuns(rs || []);
      if (rs && rs.length > 0) {
        setVizRunId((cur) => cur ?? rs[0].id);
      }
    } catch {
      setVizRuns([]);
    }
  }, []);

  useEffect(() => {
    void loadVizRuns();
  }, [loadVizRuns]);

  useEffect(() => {
    if (vizRunId) void loadViz(vizRunId);
  }, [vizRunId, loadViz]);

  /** 看板雷达图：Recall@K / MRR / Precision@K / ROUGE-L / 引用准确率 / 通过率（归一化 0~1） */
  const vizRadarOption = useMemo<EChartsOption>(() => {
    const avg = vizData?.summary?.avg || {};
    const raw: { name: string; value: number | null }[] = [
      { name: 'Recall@K', value: avg.recallAtK ?? null },
      { name: 'MRR', value: avg.mrr ?? null },
      { name: 'Precision@K', value: avg.precisionAtK ?? null },
      { name: 'ROUGE-L', value: avg.rougeL ?? null },
      { name: '引用准确率', value: avg.citationAccuracy ?? null },
      { name: '忠实度', value: avg.faithfulness ?? null },
      { name: '答案相关性', value: avg.answer_relevancy ?? null },
      { name: '上下文精确率', value: avg.context_precision ?? null },
      { name: '答案正确性', value: avg.answer_correctness ?? null },
      { name: '通过率', value: vizData?.summary?.passRate ?? null },
    ];
    const clamp = (v: number | null) => (v == null ? 0 : Math.max(0, Math.min(1, Number(v))));
    return {
      tooltip: {},
      radar: {
        indicator: raw.map((r) => ({ name: r.name, max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar',
          areaStyle: {},
          data: [{ value: raw.map((r) => clamp(r.value)), name: '指标' }],
        },
      ],
    };
  }, [vizData]);

  /** 看板分组柱状图：各分组 passRate / avgRecall */
  const vizGroupOption = useMemo<EChartsOption>(() => {
    const groups = vizData?.groups || [];
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['通过率', '平均召回'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: { type: 'category', data: groups.map((g) => g.group) },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'bar',
          barMaxWidth: 32,
          itemStyle: { color: CHART_TONES.primary, borderRadius: [4, 4, 0, 0] },
          data: groups.map((g) => g.passRate ?? 0),
        },
        {
          name: '平均召回',
          type: 'bar',
          barMaxWidth: 32,
          itemStyle: { color: CHART_TONES.success, borderRadius: [4, 4, 0, 0] },
          data: groups.map((g) => g.avgRecall ?? 0),
        },
      ],
    };
  }, [vizData]);

  /** 看板趋势折线图：最近 10 次 run 的 passRate / MRR */
  const vizTrendOption = useMemo<EChartsOption>(() => {
    const trend = vizData?.trend || [];
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['通过率', 'MRR'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: trend.map((t) => String(t.createdAt || '').slice(5, 16)),
      },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'line',
          smooth: true,
          connectNulls: true,
          itemStyle: { color: CHART_TONES.primary },
          data: trend.map((t) => t.passRate),
        },
        {
          name: 'MRR',
          type: 'line',
          smooth: true,
          connectNulls: true,
          itemStyle: { color: CHART_TONES.warning },
          data: trend.map((t) => t.mrr),
        },
      ],
    };
  }, [vizData]);

  /** 看板逐用例指标表（可排序） */
  const vizColumns: ColumnsType<RunMetricsCase> = useMemo(
    () => [
      {
        title: '用例ID',
        dataIndex: 'id',
        width: 90,
        sorter: (a, b) => String(a.id).localeCompare(String(b.id)),
      },
      {
        title: '分组',
        dataIndex: 'group',
        width: 100,
        sorter: (a, b) => String(a.group).localeCompare(String(b.group)),
      },
      {
        title: 'Recall@K',
        dataIndex: 'recallAtK',
        width: 100,
        sorter: (a, b) => (a.recallAtK ?? -1) - (b.recallAtK ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: 'MRR',
        dataIndex: 'mrr',
        width: 90,
        sorter: (a, b) => (a.mrr ?? -1) - (b.mrr ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: 'Precision@K',
        dataIndex: 'precisionAtK',
        width: 110,
        sorter: (a, b) => (a.precisionAtK ?? -1) - (b.precisionAtK ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: 'ROUGE-L',
        dataIndex: 'rougeL',
        width: 100,
        sorter: (a, b) => (a.rougeL ?? -1) - (b.rougeL ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: 'nDCG@K',
        dataIndex: 'ndcgAtK',
        width: 100,
        sorter: (a, b) => (a.ndcgAtK ?? -1) - (b.ndcgAtK ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: 'BLEU',
        dataIndex: 'bleu',
        width: 90,
        sorter: (a, b) => (a.bleu ?? -1) - (b.bleu ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: '引用准确率',
        dataIndex: 'citationAccuracy',
        width: 100,
        sorter: (a, b) => (a.citationAccuracy ?? -1) - (b.citationAccuracy ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: '幻觉率',
        dataIndex: 'hallucinationRate',
        width: 90,
        sorter: (a, b) => (a.hallucinationRate ?? -1) - (b.hallucinationRate ?? -1),
        render: (v: number | null) => formatDecimal(v, 3),
      },
      {
        title: '通过',
        dataIndex: 'passed',
        width: 80,
        sorter: (a, b) => Number(a.passed) - Number(b.passed),
        render: (v: boolean) =>
          v ? <StatusTag tone="success">通过</StatusTag> : <StatusTag tone="error">未通过</StatusTag>,
      },
    ],
    [],
  );

  return (
    <div className={styles.section}>
      <SectionCard
        title="指标看板"
        description="汇总单次评测的雷达指标、分组表现与逐用例明细；趋势取该数据集最近 10 次 run"
        extra={
          <Space wrap>
            <span className={styles.metaText}>评测批次：</span>
            <Select
              className={styles.runSelect}
              value={vizRunId}
              onChange={setVizRunId}
              placeholder="选择评测批次"
              options={vizRuns.map((r) => ({
                value: r.id,
                label: `${String(r.created_at || '').slice(0, 16)} · ${r.dataset_name || r.id.slice(0, 8)}`,
              }))}
            />
            <Button
              icon={<ReloadOutlined />}
              loading={vizLoading}
              onClick={() => vizRunId && void loadViz(vizRunId)}
            >
              刷新
            </Button>
          </Space>
        }
      >
        <span className={styles.metaText}>
          雷达与分组数据来自 AI 服务（RAGAS 历史），与后端批次是两套数据源。
        </span>
      </SectionCard>

      <div className={styles.chartRow}>
        <SectionCard title="指标雷达（归一化 0~1）" flush>
          {!vizData ? (
            <EmptyState title={vizLoading ? '加载中' : '暂无评测数据'} />
          ) : (
            <ReactECharts className={styles.chart} option={vizRadarOption} notMerge />
          )}
        </SectionCard>
        <SectionCard title="分组表现" flush>
          {vizData && vizData.groups.length > 0 ? (
            <ReactECharts className={styles.chart} option={vizGroupOption} notMerge />
          ) : (
            <EmptyState title="暂无分组数据" />
          )}
        </SectionCard>
      </div>

      <SectionCard title="最近 10 次评测趋势" flush>
        {vizData && vizData.trend.length > 0 ? (
          <ReactECharts className={styles.chart} option={vizTrendOption} notMerge />
        ) : (
          <EmptyState title="暂无趋势数据" />
        )}
      </SectionCard>

      <SectionCard title="逐用例指标" description="可排序；移动端降级为卡片列表">
        <DataTable<RunMetricsCase>
          rowKey="id"
          size="small"
          loading={vizLoading}
          columns={vizColumns}
          dataSource={vizData?.cases || []}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          emptyText={<EmptyState title="暂无用例数据" />}
          mobileTitle={(r) => `${r.group} · ${r.id}`}
        />
      </SectionCard>
    </div>
  );
}
