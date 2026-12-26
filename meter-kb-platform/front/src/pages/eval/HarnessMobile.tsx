import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Select,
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
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
} from '../../components/ui';
import {
  buildCompareOption,
  buildGroupChartOption,
  buildResultMetrics,
  buildSampleMetricNames,
  errMsg,
  fmtDuration,
  fmtMetric,
  type MetricRow,
  type RunFormValues,
} from './HarnessPage';
import styles from './Harness.module.css';

/* ============================ 卡片（表格 → 卡片） ============================ */

interface FieldItem {
  label: string;
  value: string;
}

/** 指标键值卡（结果指标 / 对比指标共用） */
function MetricCard({ name, fields }: { name: string; fields: FieldItem[] }) {
  return (
    <div className={styles.infoCard}>
      <div className={styles.infoHeader}>
        <div className={styles.infoTitle} title={name}>
          {name}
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

/** 逐样本结果卡片 */
function SampleCard({ row, metricNames }: { row: HarnessSampleRow; metricNames: string[] }) {
  const fields: FieldItem[] = [
    { label: 'ID', value: row.id || '-' },
    { label: '分组', value: row.group || '-' },
    ...metricNames.map((name) => ({ label: name, value: fmtMetric(row.metrics[name]) })),
  ];
  return (
    <div className={styles.infoCard}>
      <div className={styles.infoHeader}>
        <div className={styles.infoTitle} title={row.question}>
          {row.question || row.id || '-'}
        </div>
        {row.group ? <Tag>{row.group}</Tag> : null}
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

/** 历史实验卡片 */
function RunCard({ run, onView }: { run: HarnessRunSummary; onView: (id: string) => void }) {
  return (
    <div className={styles.infoCard}>
      <div className={styles.infoHeader}>
        <div className={styles.infoTitle} title={run.name || run.experimentId}>
          {run.name || run.experimentId || '未命名'}
        </div>
        <Button type="link" size="small" onClick={() => onView(run.experimentId)}>
          查看
        </Button>
      </div>
      <div className={styles.infoSub}>
        {run.target || '-'} · {run.dataset || '-'} · {run.startedAt || '-'} ·{' '}
        {fmtDuration(run.durationMs)}
      </div>
      {run.metrics?.length ? (
        <div className={styles.tagRow}>
          {run.metrics.map((m) => (
            <Tag key={m}>{m}</Tag>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/* ============================ 页面 ============================ */

/** 评测 Harness（移动端）：指标卡纵向堆叠、图表单列、表格改卡片、触控 ≥44px、无横向滚动 */
export default function HarnessMobile() {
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
  const groupChartOption = useMemo(
    () => buildGroupChartOption(result, resultMetrics.map((m) => m.name)),
    [result, resultMetrics],
  );
  const compareOption = useMemo(() => buildCompareOption(compareData), [compareData]);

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
      description="统一评测框架：选择目标与数据集运行实验，查看指标、逐样本结果，并与历史实验对比。"
    >
      <div className={styles.mobilePage}>
        <div className={styles.kpiStack}>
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
            <Button
              className={styles.refreshBtn}
              icon={<ReloadOutlined />}
              onClick={loadCatalog}
              loading={catalogLoading}
            >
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
            <Form.Item name="name" label="实验名称（可选）">
              <Input placeholder="留空则自动生成" allowClear />
            </Form.Item>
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
            <Form.Item name="concurrency" label="并发度">
              <InputNumber min={1} max={32} className={styles.fullWidth} />
            </Form.Item>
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
            <div className={styles.formActions}>
              <Button
                className={styles.actionBtn}
                type="primary"
                htmlType="submit"
                icon={<PlayCircleOutlined />}
                loading={running}
              >
                运行实验
              </Button>
              <Button
                className={styles.actionBtn}
                onClick={() => form.resetFields()}
                disabled={running}
              >
                重置
              </Button>
            </div>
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
                {resultMetrics.length ? (
                  <div className={styles.cardList}>
                    {resultMetrics.map((m: MetricRow) => (
                      <MetricCard
                        key={m.name}
                        name={m.name}
                        fields={[{ label: '数值', value: fmtMetric(m.value) }]}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyState title="暂无指标数据" />
                )}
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
                {result.samples.length ? (
                  <div className={styles.cardList}>
                    {result.samples.map((row) => (
                      <SampleCard
                        key={`${row.id}-${row.group}`}
                        row={row}
                        metricNames={sampleMetricNames}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyState title="暂无逐样本结果" />
                )}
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
            <Button
              className={styles.refreshBtn}
              icon={<ReloadOutlined />}
              onClick={loadRuns}
              loading={runsLoading}
            >
              刷新
            </Button>
          }
        >
          {runs.length ? (
            <div className={styles.cardList}>
              {runs.map((run) => (
                <RunCard key={run.experimentId} run={run} onView={handleView} />
              ))}
            </div>
          ) : (
            <EmptyState title="暂无历史实验" />
          )}
        </SectionCard>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <SwapOutlined />
              实验对比
            </span>
          }
        >
          <div className={styles.compareStack}>
            <Select
              placeholder="选择实验 A"
              value={compareA}
              onChange={setCompareA}
              options={runOptions}
              showSearch
              optionFilterProp="label"
            />
            <Select
              placeholder="选择实验 B"
              value={compareB}
              onChange={setCompareB}
              options={runOptions}
              showSearch
              optionFilterProp="label"
            />
            <Button
              className={styles.actionBtn}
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
              {compareData.metrics.length ? (
                <div className={styles.cardList}>
                  {compareData.metrics.map((m) => (
                    <MetricCard
                      key={m.name}
                      name={m.name}
                      fields={compareData.experiments.map((exp) => ({
                        label: exp.name || exp.experimentId,
                        value: fmtMetric(m.values[exp.experimentId]),
                      }))}
                    />
                  ))}
                </div>
              ) : (
                <EmptyState title="暂无可对比指标" />
              )}
              {compareData.metrics.length ? (
                <ReactECharts className={styles.chart} option={compareOption} notMerge />
              ) : null}
            </div>
          ) : (
            <EmptyState title="选择两个历史实验后点击「对比」" />
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
