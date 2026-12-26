import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Alert, Progress, Steps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { opsApi } from '../../api';
import { getMetricsSummary } from '../../api/metricsViz';
import type { MetricSample, MetricsSummary } from '../../api/metricsViz';
import {
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import { formatDecimal, formatNumber, formatPercent } from '../../lib/format';
import { brand, neutral, semantic } from '../../theme/tokens';
import styles from './ops.module.css';

/* ============================ 类型与常量 ============================ */

/** 组件健康状态 */
export interface ComponentItem {
  name: string;
  status: string;
  latencyMs: number | null;
  detail: string;
}

/** /api/ops/health 返回结构（接口层是弱类型，这里收敛成页面视图） */
export interface OpsHealth {
  overall?: string;
  checkedAt?: string;
  alerts?: string[];
  components?: ComponentItem[];
}

/** 入库文件引用：接口可能返回字符串或对象 */
export interface IngestFileRef {
  fileName?: string;
  name?: string;
}

/** /api/ops/ingest/progress 返回结构 */
export interface OpsProgress {
  stage?: string;
  running?: boolean;
  parsed?: number;
  total?: number;
  stageText?: string;
  message?: string;
  files?: Array<string | IngestFileRef>;
}

/** /api/ops/overview 返回结构 */
export interface OpsOverview {
  documents?: { files?: number; chunks?: number };
  tokens?: { today?: number };
  evalRuns?: number;
}

/** 图表色板：全部取自设计令牌，禁止硬编码色值 */
const CHART_PALETTE = [
  brand.primary,
  brand.primaryHover,
  brand.primaryActive,
  semantic.success,
  semantic.warning,
  semantic.error,
];

/** 组件状态 → 语义色 + 文案 + 卡片描边类名 */
export const STATUS_META: Record<string, { tone: StatusTone; label: string; cardClass: string }> = {
  up: { tone: 'success', label: '正常', cardClass: styles.componentUp },
  down: { tone: 'error', label: '不可用', cardClass: styles.componentDown },
  degraded: { tone: 'warning', label: '降级', cardClass: styles.componentDegraded },
};

/** 未知状态兜底：灰色描边 + 原样文案 */
const UNKNOWN_STATUS = { tone: 'neutral' as StatusTone, label: '', cardClass: styles.componentUnknown };

/** 整体健康 → 语义色 + 文案 */
export const OVERALL_META: Record<string, { tone: StatusTone; label: string }> = {
  healthy: { tone: 'success', label: '整体健康' },
  degraded: { tone: 'warning', label: '部分降级' },
  down: { tone: 'error', label: '存在故障' },
};

/** 取组件状态元信息 */
export function statusMetaOf(status: string) {
  return STATUS_META[status] ?? { ...UNKNOWN_STATUS, label: status };
}

/** 把 ops 接口的弱类型返回收敛为页面强类型视图 */
export function asOpsHealth(raw: unknown): OpsHealth {
  return raw as OpsHealth;
}

export function asOpsProgress(raw: unknown): OpsProgress {
  return raw as OpsProgress;
}

export function asOpsOverview(raw: unknown): OpsOverview {
  return raw as OpsOverview;
}

/* ============================ AI 指标解析工具 ============================ */

/** 取指定指标族的全部样本 */
function samplesOf(metrics: MetricSample[], name: string): MetricSample[] {
  return metrics.filter((m) => m.name === name);
}

/** 计算 Prometheus 直方图每个桶的非累计计数（跨其它 label 求和，剔除 +Inf） */
function histogramBuckets(metrics: MetricSample[], base: string): { labels: string[]; counts: number[] } {
  const cumulative = new Map<string, number>();
  for (const s of metrics.filter((m) => m.name === `${base}_bucket`)) {
    const le = s.labels?.le;
    if (le == null) continue;
    cumulative.set(le, (cumulative.get(le) ?? 0) + s.value);
  }
  const leKeys = [...cumulative.keys()]
    .filter((le) => le !== '+Inf')
    .sort((a, b) => parseFloat(a) - parseFloat(b));
  const counts: number[] = [];
  let prev = 0;
  for (const le of leKeys) {
    const cum = cumulative.get(le) ?? 0;
    counts.push(Math.max(cum - prev, 0));
    prev = cum;
  }
  return { labels: leKeys, counts };
}

/** 按某个 label 聚合 Counter 值 */
function counterByLabel(metrics: MetricSample[], name: string, labelKey: string) {
  const map = new Map<string, number>();
  for (const s of samplesOf(metrics, name)) {
    const key = s.labels?.[labelKey] || 'unknown';
    map.set(key, (map.get(key) ?? 0) + s.value);
  }
  return [...map.entries()].map(([n, value]) => ({ name: n, value }));
}

/** Token 消耗按 model 聚合（优先取 kind=total，缺失时回退累加其它 kind） */
function tokensByModel(metrics: MetricSample[]) {
  const totalMap = new Map<string, number>();
  const otherMap = new Map<string, number>();
  for (const s of samplesOf(metrics, 'kb_tokens_total')) {
    const model = s.labels?.model || 'unknown';
    if ((s.labels?.kind || 'total') === 'total') {
      totalMap.set(model, (totalMap.get(model) ?? 0) + s.value);
    } else {
      otherMap.set(model, (otherMap.get(model) ?? 0) + s.value);
    }
  }
  const models = new Set([...totalMap.keys(), ...otherMap.keys()]);
  return [...models].map((name) => ({
    name,
    value: totalMap.get(name) ?? otherMap.get(name) ?? 0,
  }));
}

/** 工具调用次数 / 失败次数（按工具名对齐） */
function toolStats(metrics: MetricSample[]) {
  const calls = counterByLabel(metrics, 'kb_tool_calls_total', 'tool');
  const failures = counterByLabel(metrics, 'kb_tool_failures_total', 'tool');
  const names = [...new Set([...calls.map((c) => c.name), ...failures.map((f) => f.name)])];
  return names.map((name) => ({
    name,
    calls: calls.find((c) => c.name === name)?.value ?? 0,
    failures: failures.find((f) => f.name === name)?.value ?? 0,
  }));
}

/* ============================ 图表配置（移动页复用） ============================ */

/** 检索延迟分布（Histogram 桶 → 柱状图） */
export function buildRetrievalOption(metrics: MetricSample[]): EChartsOption {
  const { labels, counts } = histogramBuckets(metrics, 'kb_retrieval_latency_ms');
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 24, bottom: 40 },
    xAxis: { type: 'category', name: 'ms', data: labels },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        barMaxWidth: 36,
        itemStyle: { color: brand.primary, borderRadius: [4, 4, 0, 0] },
        data: counts,
      },
    ],
  };
}

/** LLM 调用次数（按 model） */
export function buildLlmCallsOption(metrics: MetricSample[]): EChartsOption {
  const data = counterByLabel(metrics, 'kb_llm_calls_total', 'model');
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 24, bottom: 40 },
    xAxis: { type: 'category', data: data.map((d) => d.name) },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        barMaxWidth: 42,
        itemStyle: { color: brand.primaryHover, borderRadius: [4, 4, 0, 0] },
        data: data.map((d) => d.value),
      },
    ],
  };
}

/** Token 消耗（按 model，饼图） */
export function buildTokenPieOption(metrics: MetricSample[]): EChartsOption {
  const data = tokensByModel(metrics);
  return {
    color: CHART_PALETTE,
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { type: 'scroll', bottom: 0 },
    series: [
      {
        type: 'pie',
        radius: ['40%', '66%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderColor: neutral.bgContainer, borderWidth: 2 },
        label: { show: false },
        data: data.map((d) => ({ name: d.name, value: d.value })),
      },
    ],
  };
}

/** 工具调用次数 / 失败（按工具名，分组柱状图） */
export function buildToolCallOption(metrics: MetricSample[]): EChartsOption {
  const stats = toolStats(metrics);
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['调用次数', '失败次数'], top: 0 },
    grid: { left: 48, right: 20, top: 32, bottom: 40 },
    xAxis: { type: 'category', data: stats.map((s) => s.name) },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        name: '调用次数',
        type: 'bar',
        barMaxWidth: 30,
        itemStyle: { color: brand.primary, borderRadius: [4, 4, 0, 0] },
        data: stats.map((s) => s.calls),
      },
      {
        name: '失败次数',
        type: 'bar',
        barMaxWidth: 30,
        itemStyle: { color: semantic.error, borderRadius: [4, 4, 0, 0] },
        data: stats.map((s) => s.failures),
      },
    ],
  };
}

/** 请求错误率仪表盘（0~1，越高越危险） */
export function buildErrorRateOption(rate: number): EChartsOption {
  return {
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 1,
        progress: { show: true, width: 18, roundCap: true },
        axisLine: {
          lineStyle: {
            width: 18,
            color: [
              [0.5, semantic.success],
              [1, semantic.error],
            ],
          },
        },
        axisTick: { show: false },
        splitLine: { length: 8, distance: 0 },
        axisLabel: { distance: 18, formatter: (v: number) => `${Math.round(v * 100)}%` },
        pointer: { length: '58%' },
        detail: {
          valueAnimation: true,
          formatter: (v: number) => formatPercent(v, 2),
          fontSize: 20,
        },
        title: { show: false },
        data: [{ value: rate }],
      },
    ],
  };
}

/* ============================ 页面 ============================ */

/** 运维监控（桌面端）：健康检查 / 入库进度 / 平台总览，每 3 秒轮询；AI 指标每 5 秒轮询 */
export default function OpsMonitorPage() {
  const [health, setHealth] = useState<OpsHealth | null>(null);
  const [progress, setProgress] = useState<OpsProgress | null>(null);
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const [h, p, o] = await Promise.all([
          opsApi.health(),
          opsApi.ingestProgress(),
          opsApi.overview(),
        ]);
        if (cancelled) return;
        setHealth(asOpsHealth(h));
        setProgress(asOpsProgress(p));
        setOverview(asOpsOverview(o));
      } catch {
        // 拦截器已提示；保留上一次成功数据，下一轮继续尝试
      }
    };

    void tick();
    timer = window.setInterval(() => {
      void tick();
    }, 3000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  // AI 指标：每 5 秒轮询刷新（独立于健康检查的 3 秒轮询）
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const data = await getMetricsSummary();
        if (cancelled) return;
        setMetrics(data);
      } catch {
        // 网络/服务不可用时静默降级，保留上一次数据，下一轮继续尝试
      }
    };

    void tick();
    timer = window.setInterval(() => {
      void tick();
    }, 5000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  const overallMeta = OVERALL_META[health?.overall ?? 'healthy'] ?? OVERALL_META.healthy;

  /** 入库阶段映射到 Steps 索引与状态 */
  const stageIndexMap: Record<string, number> = {
    idle: 0,
    parse: 0,
    index: 1,
    done: 2,
    error: 2,
  };
  const stage = progress?.stage ?? 'idle';
  const stepCurrent = stageIndexMap[stage] ?? 0;
  const stepStatus =
    stage === 'error' ? 'error' : stage === 'done' ? 'finish' : progress?.running ? 'process' : 'wait';
  const total = progress?.total ?? 0;
  const percent =
    progress && total > 0
      ? Math.min(Math.round(((progress.parsed ?? 0) / total) * 100), 100)
      : stage === 'done'
        ? 100
        : 0;

  // ============================ AI 指标派生数据 ============================
  const metricsList = metrics?.metrics ?? [];
  const aiAvailable = metrics?.available ?? false;
  const errorRate = metrics?.requests?.errorRate ?? 0;

  const retrievalOption = useMemo(() => buildRetrievalOption(metricsList), [metrics]);
  const llmCallsOption = useMemo(() => buildLlmCallsOption(metricsList), [metrics]);
  const tokenOption = useMemo(() => buildTokenPieOption(metricsList), [metrics]);
  const toolOption = useMemo(() => buildToolCallOption(metricsList), [metrics]);
  const errorRateOption = useMemo(() => buildErrorRateOption(errorRate), [errorRate]);

  const componentColumns: ColumnsType<ComponentItem> = [
    { title: '组件', dataIndex: 'name', width: 140 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => {
        const meta = statusMetaOf(v);
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    {
      title: '延迟(ms)',
      dataIndex: 'latencyMs',
      width: 110,
      render: (v: number | null) => (v == null ? '-' : formatNumber(v)),
    },
    { title: '详情', dataIndex: 'detail', ellipsis: true },
  ];

  /** 组件健康卡片（桌面 3 列） */
  const componentCards: ReactNode[] = (health?.components ?? []).map((c) => {
    const meta = statusMetaOf(c.status);
    return (
      <div className={`${styles.componentCard} ${meta.cardClass}`} key={c.name}>
        <div className={styles.componentHead}>
          <span className={styles.componentName}>{c.name}</span>
          <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
        </div>
        <div className={styles.componentMeta}>
          延迟：{c.latencyMs == null ? '-' : `${formatNumber(c.latencyMs)} ms`}
        </div>
        <div className={styles.componentDetail} title={c.detail}>
          {c.detail}
        </div>
      </div>
    );
  });

  return (
    <PageContainer
      title="运维监控"
      description={`全链路健康检查与入库进度，每 3 秒自动刷新。${
        health?.checkedAt ? `最近检查：${health.checkedAt}` : ''
      }`}
      extra={<StatusTag tone={overallMeta.tone}>{overallMeta.label}</StatusTag>}
    >
      <div className={styles.page}>
        {health?.alerts && health.alerts.length > 0 && (
          <SectionCard title="告警" description={`${health.alerts.length} 条异常`}>
            <div className={styles.alertList}>
              {health.alerts.map((a, i) => (
                <Alert key={i} type="error" showIcon message={a} />
              ))}
            </div>
          </SectionCard>
        )}

        <SectionCard title="组件健康" description="各探测项的状态、延迟与详情">
          <div className={styles.componentGrid}>
            {componentCards.length > 0 ? (
              componentCards
            ) : (
              <EmptyState title="暂无健康数据" description="等待下一轮探测（每 3 秒）" />
            )}
          </div>
          <div className={styles.tableBlock}>
            <DataTable<ComponentItem>
              rowKey="name"
              size="small"
              columns={componentColumns}
              dataSource={health?.components ?? []}
              pagination={false}
              emptyText="暂无健康数据"
            />
          </div>
        </SectionCard>

        <SectionCard title="入库进度" description="解析文档 → 构建索引 → 完成">
          <Steps
            current={stepCurrent}
            status={stepStatus}
            items={[{ title: '解析文档' }, { title: '构建索引' }, { title: '完成' }]}
          />
          <div className={styles.progressHead}>
            <span>
              {progress?.stageText || '空闲'}
              {progress?.running ? '（进行中）' : ''}
            </span>
            <span className={styles.progressMeta}>
              已解析 {formatNumber(progress?.parsed ?? 0)} / {formatNumber(total)}
            </span>
          </div>
          <Progress
            className={styles.progressBar}
            percent={percent}
            status={stage === 'error' ? 'exception' : stage === 'done' ? 'success' : 'active'}
          />
          {progress?.message && (
            <div className={styles.progressMessage}>{progress.message}</div>
          )}
          {progress?.files && progress.files.length > 0 && (
            <div className={styles.fileTags}>
              {progress.files.map((f, i) => (
                <span className={styles.fileTag} key={i}>
                  {typeof f === 'string' ? f : f.fileName || f.name || JSON.stringify(f)}
                </span>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="平台总览" description="知识库、Token 与评测批次的当前规模">
          <div className={styles.kpiGrid}>
            <StatCard label="文档文件数" value={formatNumber(overview?.documents?.files ?? 0)} />
            <StatCard label="向量块总数" value={formatNumber(overview?.documents?.chunks ?? 0)} />
            <StatCard label="今日 Token" value={formatNumber(overview?.tokens?.today ?? 0)} />
            <StatCard label="评测批次" value={formatNumber(overview?.evalRuns ?? 0)} />
          </div>
        </SectionCard>

        <SectionCard
          title="AI 指标"
          description={`每 5 秒自动刷新${
            metrics?.uptimeSeconds != null ? ` · 运行 ${Math.round(metrics.uptimeSeconds)}s` : ''
          }`}
        >
          {!aiAvailable ? (
            <EmptyState
              title={metrics ? 'Prometheus 指标不可用' : '暂无 AI 指标数据'}
              description={
                metrics ? 'prometheus_client 未安装，服务降级运行' : '等待下一轮采集（每 5 秒）'
              }
            />
          ) : (
            <>
              <div className={styles.kpiGrid}>
                <StatCard
                  label="TTFT P50"
                  value={formatDecimal(metrics?.ttft?.p50 ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="TTFT P95"
                  value={formatDecimal(metrics?.ttft?.p95 ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="TTFT 均值"
                  value={formatDecimal(metrics?.ttft?.avg ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="请求错误率"
                  value={
                    <span className={errorRate > 0.05 ? styles.dangerText : undefined}>
                      {formatPercent(errorRate, 2)}
                    </span>
                  }
                />
              </div>

              <div className={styles.chartGrid}>
                <SectionCard title="检索延迟分布" flush>
                  <ReactECharts className={styles.chart} option={retrievalOption} notMerge />
                </SectionCard>
                <SectionCard title="LLM 调用次数（按模型）" flush>
                  <ReactECharts className={styles.chart} option={llmCallsOption} notMerge />
                </SectionCard>
                <SectionCard title="Token 消耗（按模型）" flush>
                  <ReactECharts className={styles.chart} option={tokenOption} notMerge />
                </SectionCard>
                <SectionCard title="工具调用次数 / 失败" flush>
                  <ReactECharts className={styles.chart} option={toolOption} notMerge />
                </SectionCard>
                <SectionCard title="请求错误率" flush>
                  <ReactECharts className={styles.chart} option={errorRateOption} notMerge />
                </SectionCard>
              </div>
            </>
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
