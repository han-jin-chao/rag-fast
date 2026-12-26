import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Descriptions, Space } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { mcpApi, opsApi } from '../../api';
import type { HealthStatus, IngestStatus, McpStatus, McpTool } from '../../api/types';
import { getMetricsSummary } from '../../api/metricsViz';
import type {
  HistogramGroup,
  MetricSample,
  MetricsSummary,
  RequestsSummary,
  TtftSummary,
} from '../../api/metricsViz';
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
import { formatNumber, formatPercent } from '../../lib/format';
import { brand, semantic } from '../../theme/tokens';
import styles from './OpsMonitorPage.module.css';

/** 组件健康行（HealthStatus.components 元素） */
export type ComponentRow = NonNullable<HealthStatus['components']>[number];

/** 运维数据轮询间隔（ms）：与旧页面一致，3 秒 */
export const OPS_POLL_MS = 3000;

/** AI 指标轮询间隔（ms）：与旧页面一致，5 秒 */
export const METRIC_POLL_MS = 5000;

/** 秒 → 毫秒展示 */
export function fmtMs(v?: number): string {
  if (v == null || !Number.isFinite(v)) return '-';
  return `${(v * 1000).toFixed(0)} ms`;
}

/** 组件状态 → 语义色（UP/OK 绿、DOWN 红、其余琥珀） */
export function componentTone(status?: string): StatusTone {
  if (status === 'UP' || status === 'OK') return 'success';
  if (status === 'DOWN') return 'error';
  if (!status) return 'neutral';
  return 'warning';
}

/** 平台整体状态 → 语义色（UP 绿、其余红、未知中性） */
export function healthTone(status?: string): StatusTone {
  if (!status) return 'neutral';
  return status === 'UP' ? 'success' : 'error';
}

export const componentColumns: ColumnsType<ComponentRow> = [
  { title: '组件', dataIndex: 'name', key: 'name' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: string) => <StatusTag tone={componentTone(s)}>{s || '-'}</StatusTag>,
  },
  {
    title: '延迟(ms)',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    render: (v: number | null) => (v == null ? '-' : v),
  },
  { title: '详情', dataIndex: 'detail', key: 'detail', ellipsis: true },
];

// ============================ AI 指标派生 ============================ //

/** 累积桶 → 每桶增量（用于柱状图） */
function histogramBars(groups?: Record<string, HistogramGroup>) {
  if (!groups) return { labels: [] as string[], values: [] as number[] };
  const agg = new Map<number | null, number>();
  Object.values(groups).forEach((g) => {
    (g.buckets || []).forEach((b) => {
      agg.set(b.le, (agg.get(b.le) ?? 0) + b.count);
    });
  });
  const les = Array.from(agg.keys()).sort((a, b) => {
    if (a === null) return 1;
    if (b === null) return -1;
    return a - b;
  });
  const labels: string[] = [];
  const values: number[] = [];
  let prev = 0;
  les.forEach((le) => {
    const cum = agg.get(le) ?? 0;
    labels.push(le === null ? '+Inf' : `${le}s`);
    values.push(Math.max(0, cum - prev));
    prev = cum;
  });
  return { labels, values };
}

/** LLM 调用次数 / Token 消耗（按 model） */
function llmByModel(metrics?: MetricSample[]) {
  const calls = new Map<string, number>();
  const tokens = new Map<string, number>();
  (metrics || []).forEach((m) => {
    const model = m.labels?.model || 'unknown';
    if (m.name === 'ecom_llm_calls_total') {
      calls.set(model, (calls.get(model) ?? 0) + m.value);
    } else if (m.name === 'ecom_tokens_total' && m.labels?.kind === 'total') {
      tokens.set(model, (tokens.get(model) ?? 0) + m.value);
    }
  });
  const models = Array.from(new Set([...calls.keys(), ...tokens.keys()]));
  return {
    models,
    calls: models.map((m) => calls.get(m) ?? 0),
    tokens: models.map((m) => tokens.get(m) ?? 0),
  };
}

/** 工具调用 / 失败（按 tool） */
function toolStats(metrics?: MetricSample[]) {
  const calls = new Map<string, number>();
  const fails = new Map<string, number>();
  (metrics || []).forEach((m) => {
    const tool = m.labels?.tool || 'unknown';
    if (m.name === 'ecom_tool_calls_total') {
      calls.set(tool, (calls.get(tool) ?? 0) + m.value);
    } else if (m.name === 'ecom_tool_failures_total') {
      fails.set(tool, (fails.get(tool) ?? 0) + m.value);
    }
  });
  const tools = Array.from(new Set([...calls.keys(), ...fails.keys()]));
  return {
    tools,
    calls: tools.map((t) => calls.get(t) ?? 0),
    fails: tools.map((t) => fails.get(t) ?? 0),
  };
}

/** AI 指标派生视图：桌面与移动端共用同一份口径，避免两套数字漂移 */
export interface AiMetricViews {
  lat: { labels: string[]; values: number[] };
  llm: { models: string[]; calls: number[]; tokens: number[] };
  tool: { tools: string[]; calls: number[]; fails: number[] };
  ttft?: TtftSummary;
  req?: RequestsSummary;
  errorRate: number;
  uptimeSeconds?: number;
  hasLat: boolean;
  hasLlm: boolean;
  hasTool: boolean;
}

export function deriveAiMetricViews(summary: MetricsSummary | null): AiMetricViews {
  const lat = histogramBars(summary?.histograms?.['ecom_retrieval_latency_seconds']);
  const llm = llmByModel(summary?.metrics);
  const tool = toolStats(summary?.metrics);
  return {
    lat,
    llm,
    tool,
    ttft: summary?.ttft,
    req: summary?.requests,
    errorRate: summary?.requests?.errorRate ?? 0,
    uptimeSeconds: summary?.uptimeSeconds,
    hasLat: lat.values.some((v) => v > 0),
    hasLlm: llm.models.length > 0,
    hasTool: tool.tools.length > 0,
  };
}

/** 图表构建选项：compact 供移动端使用（收紧留白、横轴标签旋转避免重叠） */
export interface ChartBuildOptions {
  compact?: boolean;
}

export function buildLatencyOption(
  views: AiMetricViews,
  options: ChartBuildOptions = {},
): EChartsOption {
  const compact = options.compact ?? false;
  return {
    color: [brand.primary],
    tooltip: { trigger: 'axis' },
    grid: compact
      ? { left: 40, right: 12, top: 24, bottom: 40 }
      : { left: 48, right: 24, top: 24, bottom: 44 },
    xAxis: {
      type: 'category',
      name: '延迟',
      data: views.lat.labels,
      axisLabel: { rotate: compact ? 45 : 30, fontSize: 11 },
    },
    yAxis: { type: 'value', name: '次数' },
    series: [{ name: '检索次数', type: 'bar', data: views.lat.values }],
  };
}

export function buildLlmOption(
  views: AiMetricViews,
  options: ChartBuildOptions = {},
): EChartsOption {
  const compact = options.compact ?? false;
  return {
    color: [brand.primary, semantic.info],
    tooltip: { trigger: 'axis' },
    legend: { data: ['调用次数', 'Token 消耗'] },
    grid: compact
      ? { left: 44, right: 44, top: 32, bottom: 40 }
      : { left: 56, right: 56, top: 32, bottom: 28 },
    xAxis: {
      type: 'category',
      data: views.llm.models,
      ...(compact ? { axisLabel: { rotate: 45, fontSize: 11 } } : {}),
    },
    yAxis: [{ type: 'value', name: '次数' }, { type: 'value', name: 'Token' }],
    series: [
      { name: '调用次数', type: 'bar', data: views.llm.calls },
      { name: 'Token 消耗', type: 'line', yAxisIndex: 1, smooth: true, data: views.llm.tokens },
    ],
  };
}

export function buildToolOption(
  views: AiMetricViews,
  options: ChartBuildOptions = {},
): EChartsOption {
  const compact = options.compact ?? false;
  return {
    color: [semantic.success, semantic.error],
    tooltip: { trigger: 'axis' },
    legend: { data: ['调用', '失败'] },
    grid: compact
      ? { left: 40, right: 12, top: 32, bottom: 40 }
      : { left: 48, right: 24, top: 32, bottom: 28 },
    xAxis: {
      type: 'category',
      data: views.tool.tools,
      ...(compact ? { axisLabel: { rotate: 45, fontSize: 11 } } : {}),
    },
    yAxis: { type: 'value' },
    series: [
      { name: '调用', type: 'bar', data: views.tool.calls },
      { name: '失败', type: 'bar', data: views.tool.fails },
    ],
  };
}

export function buildErrorRateOption(errorRate: number): EChartsOption {
  return {
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 1,
        radius: '90%',
        progress: { show: true },
        axisLine: { lineStyle: { width: 10 } },
        detail: { formatter: (v: number) => `${(v * 100).toFixed(2)}%`, fontSize: 18 },
        data: [{ value: errorRate, name: '请求错误率' }],
      },
    ],
  };
}

// ============================ 数据加载 ============================ //

/** 运维监控快照：5 路接口结果 */
export interface OpsMonitorSnapshot {
  health: HealthStatus | null;
  ingest: IngestStatus | null;
  overview: Record<string, unknown> | null;
  mcp: McpStatus | null;
  tools: McpTool[];
}

const EMPTY_SNAPSHOT: OpsMonitorSnapshot = {
  health: null,
  ingest: null,
  overview: null,
  mcp: null,
  tools: [],
};

/**
 * 运维监控数据：健康检查 / 组件状态 / 入库进度 / MCP 状态与工具。
 * 每 3 秒轮询；手动刷新时置 loading（按钮转圈）。
 * 与旧页面口径一致：Promise.allSettled 下某一路失败不影响其余区块，失败那一路保留上次成功值。
 */
export function useOpsMonitorData() {
  const [snapshot, setSnapshot] = useState<OpsMonitorSnapshot>(EMPTY_SNAPSHOT);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async (manual = false) => {
    if (manual) setLoading(true);
    const [health, ingest, overview, mcp, tools] = await Promise.allSettled([
      opsApi.health(),
      opsApi.ingestProgress(),
      opsApi.overview(),
      mcpApi.status(),
      mcpApi.tools(),
    ]);
    setSnapshot((prev) => ({
      health: health.status === 'fulfilled' ? health.value : prev.health,
      ingest: ingest.status === 'fulfilled' ? ingest.value : prev.ingest,
      overview: overview.status === 'fulfilled' ? overview.value : prev.overview,
      mcp: mcp.status === 'fulfilled' ? mcp.value : prev.mcp,
      tools: tools.status === 'fulfilled' ? tools.value : prev.tools,
    }));
    if (manual) setLoading(false);
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), OPS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const refresh = useCallback(() => {
    void load(true);
  }, [load]);

  return { ...snapshot, loading, refresh };
}

/**
 * AI 指标数据：每 5 秒刷新。
 * 指标端点不可用时静默失败，不影响页面其它区块（与旧页面一致）。
 */
export function useAiMetrics(): MetricsSummary | null {
  const [summary, setSummary] = useState<MetricsSummary | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const next = await getMetricsSummary();
        if (alive) setSummary(next);
      } catch {
        // 指标端点不可用时静默，不影响页面其它区块
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), METRIC_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  return summary;
}

// ============================ 页面 ============================ //

/** 运维监控（桌面端）：健康探测 / 组件状态 / 入库进度 / MCP / AI 指标 */
export default function OpsMonitorPage() {
  const { health, ingest, overview, mcp, tools, loading, refresh } = useOpsMonitorData();
  const summary = useAiMetrics();
  const views = deriveAiMetricViews(summary);
  const uptime = views.uptimeSeconds;

  return (
    <PageContainer
      title="运维监控"
      description="健康探测、组件状态、入库进度与 MCP 连接状态，每 3 秒自动刷新。"
      extra={
        <Space size={12} align="center">
          <span className={styles.refreshHint}>每 3 秒自动刷新</span>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={refresh}>
            立即刷新
          </Button>
        </Space>
      }
    >
      <div className={styles.body}>
        {health?.alerts?.length ? (
          <Alert
            type="warning"
            showIcon
            message={health.alerts.join('；')}
            className={styles.alert}
          />
        ) : null}

        <div className={styles.splitGrid}>
          <SectionCard
            title="平台健康"
            description={health?.checkedAt ? `检查时间 ${health.checkedAt}` : '等待首次检查'}
            extra={
              <StatusTag tone={healthTone(health?.status)}>{health?.status || '未知'}</StatusTag>
            }
          >
            <DataTable<ComponentRow>
              rowKey={(r) => r.name}
              size="small"
              pagination={false}
              dataSource={health?.components ?? []}
              columns={componentColumns}
              emptyText="暂无组件状态"
            />
          </SectionCard>

          <div className={styles.stack}>
            <SectionCard
              title="入库进度"
              description={ingest?.lastTime ? `上次 ${ingest.lastTime}` : '暂无记录'}
              extra={
                <StatusTag tone={ingest?.running ? 'info' : 'neutral'}>
                  {ingest?.running ? '入库中' : '空闲'}
                </StatusTag>
              }
            >
              <pre className={styles.jsonBlock}>
                {ingest?.lastResult ? JSON.stringify(ingest.lastResult, null, 2) : '暂无入库结果'}
              </pre>
            </SectionCard>

            <SectionCard title="MCP 状态">
              <Descriptions column={1} size="small">
                <Descriptions.Item label="连接状态">
                  {mcp ? (
                    <StatusTag tone={mcp.connected ? 'success' : 'error'}>
                      {mcp.connected ? '已连接' : '未连接'}
                    </StatusTag>
                  ) : (
                    '-'
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="传输方式">{mcp?.transport || '-'}</Descriptions.Item>
                <Descriptions.Item label="服务">{mcp?.server || '-'}</Descriptions.Item>
                <Descriptions.Item label="工具数">{tools.length}</Descriptions.Item>
                {mcp?.lastError ? (
                  <Descriptions.Item label="最近错误">
                    <span className={styles.errorText}>{mcp.lastError}</span>
                  </Descriptions.Item>
                ) : null}
              </Descriptions>
            </SectionCard>
          </div>
        </div>

        <div className={styles.mainGrid}>
          <SectionCard title="MCP 工具列表">
            {tools.length ? (
              <div className={styles.list}>
                {tools.map((t) => (
                  <div className={styles.listItem} key={t.name}>
                    <div className={styles.listName}>{t.name}</div>
                    <div className={styles.listDesc}>{t.description || '暂无描述'}</div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="暂无 MCP 工具" />
            )}
          </SectionCard>

          <SectionCard title="运维概览">
            {overview && Object.keys(overview).length ? (
              <Descriptions column={1} size="small" bordered>
                {Object.entries(overview).map(([key, value]) => (
                  <Descriptions.Item label={key} key={key}>
                    <span className={styles.overviewValue}>
                      {typeof value === 'object' && value !== null
                        ? JSON.stringify(value)
                        : String(value ?? '-')}
                    </span>
                  </Descriptions.Item>
                ))}
              </Descriptions>
            ) : (
              <EmptyState title="暂无概览数据" />
            )}
          </SectionCard>
        </div>

        <section className={styles.metrics}>
          <div className={styles.metricsHeader}>
            <h2 className={styles.metricsTitle}>AI 指标</h2>
            <span className={styles.metricsHint}>
              每 5 秒自动刷新 · uptime {uptime != null ? `${Math.round(uptime)}s` : '-'}
            </span>
          </div>

          <div className={styles.kpiGrid}>
            <StatCard label="TTFT P50" value={fmtMs(views.ttft?.p50)} />
            <StatCard label="TTFT P95" value={fmtMs(views.ttft?.p95)} />
            <StatCard label="TTFT 样本数" value={formatNumber(views.ttft?.count ?? 0)} />
            <StatCard label="请求错误率" value={formatPercent(views.errorRate, 2)} />
          </div>

          <div className={styles.chartGrid}>
            <ChartCard title="检索延迟分布" minHeight={280}>
              {views.hasLat ? (
                <ReactECharts option={buildLatencyOption(views)} notMerge style={{ height: 280 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无检索延迟数据" />
                </div>
              )}
            </ChartCard>

            <ChartCard title="LLM 调用 / Token 消耗（按模型）" minHeight={280}>
              {views.hasLlm ? (
                <ReactECharts option={buildLlmOption(views)} notMerge style={{ height: 280 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无 LLM 调用数据" />
                </div>
              )}
            </ChartCard>
          </div>

          <div className={styles.chartGridWide}>
            <ChartCard title="工具调用 / 失败" minHeight={280}>
              {views.hasTool ? (
                <ReactECharts option={buildToolOption(views)} notMerge style={{ height: 280 }} />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无工具调用数据" />
                </div>
              )}
            </ChartCard>

            <ChartCard title="请求错误率" minHeight={280}>
              <ReactECharts
                option={buildErrorRateOption(views.errorRate)}
                notMerge
                style={{ height: 280 }}
              />
              <div className={styles.gaugeFooter}>
                请求 {views.req?.total ?? 0} · 错误 {views.req?.errors ?? 0}
              </div>
            </ChartCard>
          </div>
        </section>
      </div>
    </PageContainer>
  );
}
