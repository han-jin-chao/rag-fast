import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Col,
  Form,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  message,
} from 'antd';
import {
  BarChartOutlined,
  ExperimentOutlined,
  HistoryOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SwapOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { ColumnsType } from 'antd/es/table';
import {
  compare,
  getRun,
  getRuns,
  listDatasets,
  listMetrics,
  listTargets,
  normalizeRunDetail,
  runHarness,
  type HarnessCatalogItem,
  type HarnessCompareResult,
  type HarnessRunDetail,
  type HarnessRunSummary,
  type HarnessSampleRow,
} from '../../api/harnessViz';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
} from '../../components/ui';
import { brand, neutral, semantic } from '../../theme/tokens';
import styles from './Harness.module.css';

/* ============================ 常量与工具（移动页复用） ============================ */

/** 图表调色板：取自设计令牌，避免硬编码色值 */
export const PALETTE = [
  brand.primary,
  semantic.success,
  semantic.warning,
  semantic.error,
  brand.primaryHover,
  brand.primaryActive,
  neutral.textSecondary,
];

/** 运行实验表单字段 */
export interface RunFormValues {
  name?: string;
  target: string;
  dataset: string;
  metrics?: string[];
  concurrency: number;
}

/** 指标数值格式化：null/undefined 显示占位符 */
export function fmtMetric(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '-';
  if (Number.isInteger(v)) return String(v);
  return String(Number(v.toFixed(4)));
}

/** 耗时格式化：毫秒转可读文本 */
export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return '-';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

/** 提取接口错误信息 */
export function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/* ============================ 派生指标（移动页复用） ============================ */

export interface MetricRow {
  name: string;
  value: number | null;
}

/** 当前实验的指标表数据：指标汇总 + 逐样本出现的指标补 null */
export function buildResultMetrics(result: HarnessRunDetail | null): MetricRow[] {
  if (!result) return [];
  const map: Record<string, number | null> = { ...result.metricValues };
  result.samples.forEach((s) => {
    Object.keys(s.metrics).forEach((k) => {
      if (!(k in map)) map[k] = null;
    });
  });
  return Object.entries(map).map(([name, value]) => ({ name, value }));
}

/** 逐样本指标名（去重，保持出现顺序） */
export function buildSampleMetricNames(result: HarnessRunDetail | null): string[] {
  const names: string[] = [];
  result?.samples.forEach((s) => {
    Object.keys(s.metrics).forEach((k) => {
      if (!names.includes(k)) names.push(k);
    });
  });
  return names;
}

/* ============================ 图表配置（移动页复用） ============================ */

/** 按分组柱状图：各分组内各指标均值 */
export function buildGroupChartOption(
  result: HarnessRunDetail | null,
  metricNames: string[],
): EChartsOption {
  if (!result) return {};
  const groups = Array.from(new Set(result.samples.map((s) => s.group || '未分组')));
  const hasGroups = groups.length > 0;
  const categories = hasGroups ? groups : ['整体'];
  const series = metricNames.map((metric, idx) => ({
    name: metric,
    type: 'bar' as const,
    barMaxWidth: 36,
    itemStyle: { color: PALETTE[idx % PALETTE.length], borderRadius: [4, 4, 0, 0] },
    data: categories.map((g) => {
      if (!hasGroups) {
        const v = result.metricValues[metric];
        return typeof v === 'number' ? v : null;
      }
      const vals = result.samples
        .filter((s) => (s.group || '未分组') === g)
        .map((s) => s.metrics[metric])
        .filter((v): v is number => typeof v === 'number');
      if (!vals.length) return null;
      return Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(4));
    }),
  }));
  return {
    tooltip: { trigger: 'axis' },
    legend: { top: 0, type: 'scroll' },
    grid: { left: 56, right: 24, top: 48, bottom: 48 },
    xAxis: {
      type: 'category',
      data: categories,
      axisLabel: { rotate: categories.length > 6 ? 24 : 0 },
    },
    yAxis: { type: 'value' },
    series,
  };
}

/** 对比柱状图：指标为横轴，实验为系列 */
export function buildCompareOption(compareData: HarnessCompareResult | null): EChartsOption {
  if (!compareData) return {};
  const names = compareData.metrics.map((m) => m.name);
  return {
    tooltip: { trigger: 'axis' },
    legend: { top: 0, type: 'scroll' },
    grid: { left: 56, right: 24, top: 48, bottom: 48 },
    xAxis: {
      type: 'category',
      data: names,
      axisLabel: { rotate: names.length > 6 ? 24 : 0 },
    },
    yAxis: { type: 'value' },
    series: compareData.experiments.map((exp, idx) => ({
      name: exp.name || exp.experimentId,
      type: 'bar' as const,
      barMaxWidth: 36,
      itemStyle: { color: PALETTE[idx % PALETTE.length], borderRadius: [4, 4, 0, 0] },
      data: compareData.metrics.map((m) => {
        const v = m.values[exp.experimentId];
        return typeof v === 'number' ? v : null;
      }),
    })),
  };
}

/* ============================ 列定义 ============================ */

/** 指标列 */
export const metricColumns: ColumnsType<MetricRow> = [
  { title: '指标', dataIndex: 'name' },
  {
    title: '数值',
    dataIndex: 'value',
    width: 160,
    render: (v: number | null) => fmtMetric(v),
  },
];

/** 逐样本指标列（指标名动态） */
export function buildSampleColumns(metricNames: string[]): ColumnsType<HarnessSampleRow> {
  const base: ColumnsType<HarnessSampleRow> = [
    { title: 'ID', dataIndex: 'id', width: 120, ellipsis: true },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    {
      title: '分组',
      dataIndex: 'group',
      width: 120,
      render: (v: string) => (v ? <Tag>{v}</Tag> : '-'),
    },
  ];
  const metricCols: ColumnsType<HarnessSampleRow> = metricNames.map((name) => ({
    title: name,
    key: `metric-${name}`,
    width: 120,
    render: (_: unknown, r: HarnessSampleRow) => fmtMetric(r.metrics[name]),
  }));
  return [...base, ...metricCols];
}

/** 历史实验列 */
export function buildRunColumns(
  onView: (experimentId: string) => void,
): ColumnsType<HarnessRunSummary> {
  return [
    {
      title: '名称',
      dataIndex: 'name',
      ellipsis: true,
      render: (v: string | null | undefined, r) => v || r.experimentId || '-',
    },
    {
      title: '目标',
      dataIndex: 'target',
      width: 140,
      ellipsis: true,
      render: (v: string | null) => v || '-',
    },
    {
      title: '数据集',
      dataIndex: 'dataset',
      width: 140,
      ellipsis: true,
      render: (v: string | null) => v || '-',
    },
    {
      title: '指标',
      dataIndex: 'metrics',
      width: 200,
      render: (v: string[] | undefined) =>
        v?.length ? (
          <Space size={[4, 4]} wrap>
            {v.map((m) => (
              <Tag key={m}>{m}</Tag>
            ))}
          </Space>
        ) : (
          '-'
        ),
    },
    {
      title: '时间',
      dataIndex: 'startedAt',
      width: 180,
      render: (v: string | null | undefined) => v || '-',
    },
    {
      title: '耗时',
      dataIndex: 'durationMs',
      width: 100,
      render: (v: number | null | undefined) => fmtDuration(v),
    },
    {
      title: '操作',
      key: 'action',
      width: 90,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => onView(r.experimentId)}>
          查看
        </Button>
      ),
    },
  ];
}

/** 对比表格列：指标 + 每个实验一列 */
export function buildCompareColumns(
  compareData: HarnessCompareResult | null,
): ColumnsType<Record<string, string | number | null>> {
  if (!compareData) return [];
  return [
    { title: '指标', dataIndex: 'name', fixed: 'left' as const },
    ...compareData.experiments.map((exp) => ({
      title: exp.name || exp.experimentId,
      dataIndex: exp.experimentId,
      render: (v: string | number | null) =>
        typeof v === 'number' ? fmtMetric(v) : v == null ? '-' : String(v),
    })),
  ];
}

/** 对比表格行 */
export function buildCompareRows(
  compareData: HarnessCompareResult | null,
): Record<string, string | number | null>[] {
  if (!compareData) return [];
  return compareData.metrics.map((m) => {
    const row: Record<string, string | number | null> = { name: m.name };
    compareData.experiments.forEach((exp) => {
      const v = m.values[exp.experimentId];
      row[exp.experimentId] = typeof v === 'number' ? v : null;
    });
    return row;
  });
}

/* ============================ 页面 ============================ */

/** 评测 Harness（桌面端）：运行评测实验、查看指标与逐样本结果、对比历史实验 */
export default function HarnessPage() {
  const [form] = Form.useForm<RunFormValues>();
  const [metrics, setMetrics] = useState<HarnessCatalogItem[]>([]);
  const [targets, setTargets] = useState<HarnessCatalogItem[]>([]);
  const [datasets, setDatasets] = useState<HarnessCatalogItem[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);

  const [runs, setRuns] = useState<HarnessRunSummary[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);

  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<HarnessRunDetail | null>(null);
  const [resultLoading, setResultLoading] = useState(false);

  const [compareA, setCompareA] = useState<string | undefined>();
  const [compareB, setCompareB] = useState<string | undefined>();
  const [compareData, setCompareData] = useState<HarnessCompareResult | null>(null);
  const [comparing, setComparing] = useState(false);

  const loadRuns = useCallback(async () => {
    setRunsLoading(true);
    try {
      const data = await getRuns();
      setRuns(Array.isArray(data) ? data : []);
    } catch {
      setRuns([]);
    } finally {
      setRunsLoading(false);
    }
  }, []);

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    try {
      const [m, t, d] = await Promise.all([
        listMetrics().catch(() => []),
        listTargets().catch(() => []),
        listDatasets().catch(() => []),
      ]);
      setMetrics(Array.isArray(m) ? m : []);
      setTargets(Array.isArray(t) ? t : []);
      setDatasets(Array.isArray(d) ? d : []);
      // 首次加载时给表单填默认值
      const cur = form.getFieldsValue();
      if (!cur.target && t.length) form.setFieldValue('target', t[0].name);
      if (!cur.dataset && d.length) form.setFieldValue('dataset', d[0].name);
    } finally {
      setCatalogLoading(false);
    }
  }, [form]);

  useEffect(() => {
    loadCatalog();
    loadRuns();
  }, [loadCatalog, loadRuns]);

  /** 运行实验 */
  const handleRun = async (values: RunFormValues) => {
    setRunning(true);
    try {
      const raw = await runHarness({
        name: values.name?.trim() || undefined,
        target: values.target,
        dataset: values.dataset,
        metrics: values.metrics?.length ? values.metrics : undefined,
        concurrency: values.concurrency || 4,
      });
      const detail = normalizeRunDetail(raw);
      setResult(detail);
      message.success(`实验完成：${detail.name || detail.experimentId || '未命名'}`);
      loadRuns();
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRunning(false);
    }
  };

  /** 查看历史实验详情 */
  const handleView = async (experimentId: string) => {
    setResultLoading(true);
    try {
      const raw = await getRun(experimentId);
      setResult(normalizeRunDetail(raw));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setResultLoading(false);
    }
  };

  /** 对比两个实验 */
  const handleCompare = async () => {
    if (!compareA || !compareB) {
      message.warning('请选择两个实验进行对比');
      return;
    }
    if (compareA === compareB) {
      message.warning('请选择两个不同的实验');
      return;
    }
    setComparing(true);
    try {
      const data = await compare([compareA, compareB]);
      setCompareData(data);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setComparing(false);
    }
  };

  const resultMetrics = useMemo(() => buildResultMetrics(result), [result]);
  const sampleMetricNames = useMemo(() => buildSampleMetricNames(result), [result]);
  const sampleColumns = useMemo(() => buildSampleColumns(sampleMetricNames), [sampleMetricNames]);
  const runColumns = useMemo(() => buildRunColumns(handleView), []);
  const groupChartOption = useMemo(
    () => buildGroupChartOption(result, resultMetrics.map((m) => m.name)),
    [result, resultMetrics],
  );
  const compareOption = useMemo(() => buildCompareOption(compareData), [compareData]);
  const compareColumns = useMemo(() => buildCompareColumns(compareData), [compareData]);
  const compareRows = useMemo(() => buildCompareRows(compareData), [compareData]);

  const runOptions = useMemo(
    () =>
      runs.map((r) => ({
        value: r.experimentId,
        label: `${r.name || '未命名'}（${r.experimentId}）`,
      })),
    [runs],
  );

  const catalogEmpty = !catalogLoading && (targets.length === 0 || datasets.length === 0);

  return (
    <PageContainer
      title="评测 Harness"
      description="统一评测框架：选择目标与数据集运行实验，查看指标、逐样本结果，并与历史实验对比。指标 / 目标 / 数据集由后端 registry 注册，运行结果自动落盘保存。"
    >
      <div className={styles.page}>
        <div className={styles.kpiGrid}>
          <StatCard
            label="已注册指标"
            value={metrics.length}
            footer="registry.metrics()"
            loading={catalogLoading}
          />
          <StatCard
            label="评测目标"
            value={targets.length}
            footer="registry.targets()"
            loading={catalogLoading}
          />
          <StatCard
            label="评测数据集"
            value={datasets.length}
            footer="registry.datasets()"
            loading={catalogLoading}
          />
          <StatCard
            label="实验数"
            value={runs.length}
            footer="已保存的历史实验"
            loading={runsLoading}
          />
        </div>

        {catalogEmpty && (
          <Alert
            type="warning"
            showIcon
            message="未检测到已注册的评测目标或数据集"
            description="评测 Harness 核心模块可能尚未就绪，可稍后点击「刷新目录」重试。"
            action={
              <Button size="small" icon={<ReloadOutlined />} onClick={loadCatalog}>
                刷新目录
              </Button>
            }
          />
        )}

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <ExperimentOutlined />
              运行实验
            </span>
          }
          extra={
            <Button icon={<ReloadOutlined />} onClick={loadCatalog} loading={catalogLoading}>
              刷新目录
            </Button>
          }
        >
          <Form
            form={form}
            layout="vertical"
            onFinish={handleRun}
            initialValues={{ concurrency: 4 }}
            disabled={running}
          >
            <Row gutter={16}>
              <Col xs={24} md={6}>
                <Form.Item name="name" label="实验名称（可选）">
                  <Input placeholder="留空则自动生成" allowClear />
                </Form.Item>
              </Col>
              <Col xs={24} md={6}>
                <Form.Item
                  name="target"
                  label="评测目标"
                  rules={[{ required: true, message: '请选择评测目标' }]}
                >
                  <Select
                    placeholder="选择评测目标"
                    options={targets.map((t) => ({
                      value: t.name,
                      label: t.name,
                      title: t.description || t.name,
                    }))}
                    showSearch
                    optionFilterProp="value"
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={6}>
                <Form.Item
                  name="dataset"
                  label="评测数据集"
                  rules={[{ required: true, message: '请选择评测数据集' }]}
                >
                  <Select
                    placeholder="选择评测数据集"
                    options={datasets.map((d) => ({
                      value: d.name,
                      label: d.name,
                      title: d.description || d.name,
                    }))}
                    showSearch
                    optionFilterProp="value"
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={6}>
                <Form.Item name="concurrency" label="并发度">
                  <InputNumber min={1} max={32} className={styles.fullWidth} />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={16}>
              <Col xs={24} md={16}>
                <Form.Item name="metrics" label="评测指标（多选，留空使用目标默认指标）">
                  <Select
                    mode="multiple"
                    allowClear
                    placeholder="选择指标"
                    options={metrics.map((m) => ({
                      value: m.name,
                      label: m.name,
                      title: m.description || m.name,
                    }))}
                    optionFilterProp="value"
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item label=" ">
                  <Space>
                    <Button
                      type="primary"
                      htmlType="submit"
                      icon={<PlayCircleOutlined />}
                      loading={running}
                    >
                      运行实验
                    </Button>
                    <Button onClick={() => form.resetFields()} disabled={running}>
                      重置
                    </Button>
                  </Space>
                </Form.Item>
              </Col>
            </Row>
          </Form>
        </SectionCard>

        <Spin spinning={resultLoading}>
          {result ? (
            <div className={styles.stack}>
              <SectionCard
                title={
                  <span className={styles.titleWithIcon}>
                    <BarChartOutlined />
                    实验结果：{result.name || result.experimentId || '未命名'}
                  </span>
                }
              >
                <div className={styles.tagRow}>
                  {result.experimentId && <Tag color="blue">ID: {result.experimentId}</Tag>}
                  {result.target && <Tag>目标: {result.target}</Tag>}
                  {result.dataset && <Tag>数据集: {result.dataset}</Tag>}
                  {result.startedAt && <Tag>时间: {result.startedAt}</Tag>}
                  {result.durationMs != null && <Tag>耗时: {fmtDuration(result.durationMs)}</Tag>}
                </div>
                <DataTable<MetricRow>
                  rowKey="name"
                  size="small"
                  columns={metricColumns}
                  dataSource={resultMetrics}
                  pagination={false}
                  emptyText="暂无指标数据"
                />
              </SectionCard>

              <ChartCard
                title={
                  <span className={styles.titleWithIcon}>
                    <BarChartOutlined />
                    指标分布（按分组）
                  </span>
                }
              >
                {resultMetrics.length ? (
                  <ReactECharts className={styles.chart} option={groupChartOption} notMerge />
                ) : (
                  <EmptyState title="暂无指标数据" />
                )}
              </ChartCard>

              <SectionCard title={`逐样本结果（${result.samples.length}）`}>
                <DataTable<HarnessSampleRow>
                  rowKey={(r) => `${r.id}-${r.group}`}
                  size="small"
                  columns={sampleColumns}
                  dataSource={result.samples}
                  pagination={result.samples.length > 20 ? { pageSize: 20 } : false}
                  scroll={{ x: 'max-content' }}
                  emptyText="暂无逐样本结果"
                />
              </SectionCard>
            </div>
          ) : (
            <SectionCard>
              <EmptyState title="尚未运行或查看任何实验" />
            </SectionCard>
          )}
        </Spin>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <HistoryOutlined />
              历史实验
            </span>
          }
          extra={
            <Button icon={<ReloadOutlined />} onClick={loadRuns} loading={runsLoading}>
              刷新
            </Button>
          }
        >
          <DataTable<HarnessRunSummary>
            rowKey="experimentId"
            size="small"
            loading={runsLoading}
            columns={runColumns}
            dataSource={runs}
            pagination={runs.length > 10 ? { pageSize: 10 } : false}
            scroll={{ x: 'max-content' }}
            emptyText="暂无历史实验"
          />
        </SectionCard>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <SwapOutlined />
              实验对比
            </span>
          }
        >
          <div className={styles.compareBar}>
            <Select
              className={styles.compareSelect}
              placeholder="选择实验 A"
              value={compareA}
              onChange={setCompareA}
              options={runOptions}
              showSearch
              optionFilterProp="label"
            />
            <Select
              className={styles.compareSelect}
              placeholder="选择实验 B"
              value={compareB}
              onChange={setCompareB}
              options={runOptions}
              showSearch
              optionFilterProp="label"
            />
            <Button
              type="primary"
              icon={<SwapOutlined />}
              loading={comparing}
              onClick={handleCompare}
            >
              对比
            </Button>
          </div>
          {compareData ? (
            <div className={styles.stack}>
              <DataTable<Record<string, string | number | null>>
                rowKey="name"
                size="small"
                columns={compareColumns}
                dataSource={compareRows}
                pagination={false}
                scroll={{ x: 'max-content' }}
                emptyText="暂无可对比指标"
              />
              {compareData.metrics.length ? (
                <ReactECharts className={styles.chart} option={compareOption} notMerge />
              ) : (
                <EmptyState title="暂无可对比指标" />
              )}
            </div>
          ) : (
            <EmptyState title="选择两个历史实验后点击「对比」" />
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
