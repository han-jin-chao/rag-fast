import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  List,
  Row,
  Space,
  Table,
  Tag,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { mcpApi, opsApi } from '../api';
import type { HealthStatus, IngestStatus, McpStatus, McpTool } from '../api/types';
import { getMetricsSummary } from '../api/metricsViz';
import type {
  HistogramGroup,
  MetricSample,
  MetricsSummary,
} from '../api/metricsViz';

type ComponentRow = NonNullable<HealthStatus['components']>[number];

const componentColumns: ColumnsType<ComponentRow> = [
  { title: '组件', dataIndex: 'name', key: 'name' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: string) => (
      <Tag color={s === 'UP' || s === 'OK' ? 'green' : s === 'DOWN' ? 'red' : 'orange'}>
        {s || '-'}
      </Tag>
    ),
  },
  {
    title: '延迟(ms)',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    render: (v: number | null) => (v == null ? '-' : v),
  },
  { title: '详情', dataIndex: 'detail', key: 'detail', ellipsis: true },
];

// ============================ AI 指标看板 ============================ //

const METRIC_POLL_MS = 5000;

/** 秒 → 毫秒展示 */
function fmtMs(v?: number): string {
  if (v == null || !Number.isFinite(v)) return '-';
  return `${(v * 1000).toFixed(0)} ms`;
}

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

/** AI 指标看板：检索延迟分布 / LLM 调用与 Token / 工具调用失败 / TTFT 与错误率 */
function AiMetricsPanel() {
  const [summary, setSummary] = useState<MetricsSummary | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const s = await getMetricsSummary();
        if (alive) setSummary(s);
      } catch {
        // 指标端点不可用时静默，不影响页面其它区块
      }
    };
    load();
    const timer = window.setInterval(load, METRIC_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  const lat = histogramBars(summary?.histograms?.['ecom_retrieval_latency_seconds']);
  const llm = llmByModel(summary?.metrics);
  const tool = toolStats(summary?.metrics);
  const ttft = summary?.ttft;
  const req = summary?.requests;
  const errorRate = req?.errorRate ?? 0;

  const latOption = {
    tooltip: { trigger: 'axis' as const },
    grid: { left: 48, right: 24, top: 24, bottom: 44 },
    xAxis: {
      type: 'category' as const,
      name: '延迟',
      data: lat.labels,
      axisLabel: { rotate: 30, fontSize: 11 },
    },
    yAxis: { type: 'value' as const, name: '次数' },
    series: [
      { name: '检索次数', type: 'bar' as const, data: lat.values, itemStyle: { color: '#1677ff' } },
    ],
  } as EChartsOption;

  const llmOption = {
    tooltip: { trigger: 'axis' as const },
    legend: { data: ['调用次数', 'Token 消耗'] },
    grid: { left: 56, right: 56, top: 32, bottom: 28 },
    xAxis: { type: 'category' as const, data: llm.models },
    yAxis: [
      { type: 'value' as const, name: '次数' },
      { type: 'value' as const, name: 'Token' },
    ],
    series: [
      { name: '调用次数', type: 'bar' as const, data: llm.calls, itemStyle: { color: '#13c2c2' } },
      {
        name: 'Token 消耗',
        type: 'line' as const,
        yAxisIndex: 1,
        smooth: true,
        data: llm.tokens,
        itemStyle: { color: '#fa8c16' },
      },
    ],
  } as EChartsOption;

  const toolOption = {
    tooltip: { trigger: 'axis' as const },
    legend: { data: ['调用', '失败'] },
    grid: { left: 48, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category' as const, data: tool.tools },
    yAxis: { type: 'value' as const },
    series: [
      { name: '调用', type: 'bar' as const, data: tool.calls, itemStyle: { color: '#52c41a' } },
      { name: '失败', type: 'bar' as const, data: tool.fails, itemStyle: { color: '#cf1322' } },
    ],
  } as EChartsOption;

  const errOption = {
    series: [
      {
        type: 'gauge' as const,
        min: 0,
        max: 1,
        radius: '90%',
        progress: { show: true },
        axisLine: { lineStyle: { width: 10 } },
        detail: { formatter: (v: number) => `${(v * 100).toFixed(2)}%`, fontSize: 18 },
        data: [{ value: errorRate, name: '请求错误率' }],
      },
    ],
  } as EChartsOption;

  const hasLat = lat.values.some((v) => v > 0);
  const hasLlm = llm.models.length > 0;
  const hasTool = tool.tools.length > 0;

  return (
    <div style={{ marginTop: 24 }}>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <span className="page-hero-title">AI 指标</span>
        <span style={{ color: '#8c8c8c', fontSize: 12 }}>
          每 5 秒自动刷新 · uptime{' '}
          {summary?.uptimeSeconds != null ? `${Math.round(summary.uptimeSeconds)}s` : '-'}
        </span>
      </div>

      <Row gutter={[16, 16]}>
        {[
          { title: 'TTFT P50', value: fmtMs(ttft?.p50) },
          { title: 'TTFT P95', value: fmtMs(ttft?.p95) },
          { title: 'TTFT 样本数', value: ttft?.count ?? 0 },
          { title: '请求错误率', value: `${(errorRate * 100).toFixed(2)}%` },
        ].map((k) => (
          <Col xs={12} sm={6} key={k.title}>
            <Card className="enterprise-card">
              <div className="stat-label">{k.title}</div>
              <div className="stat-value">{k.value}</div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={12}>
          <Card title="检索延迟分布" className="enterprise-card">
            {hasLat ? (
              <ReactECharts option={latOption} style={{ height: 280 }} />
            ) : (
              <Empty description="暂无检索延迟数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="LLM 调用 / Token 消耗（按模型）" className="enterprise-card">
            {hasLlm ? (
              <ReactECharts option={llmOption} style={{ height: 280 }} />
            ) : (
              <Empty description="暂无 LLM 调用数据" />
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={16}>
          <Card title="工具调用 / 失败" className="enterprise-card">
            {hasTool ? (
              <ReactECharts option={toolOption} style={{ height: 280 }} />
            ) : (
              <Empty description="暂无工具调用数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={8}>
          <Card title="请求错误率" className="enterprise-card">
            <ReactECharts option={errOption} style={{ height: 280 }} />
            <div className="stat-sub" style={{ textAlign: 'center' }}>
              请求 {req?.total ?? 0} · 错误 {req?.errors ?? 0}
            </div>
          </Card>
        </Col>
      </Row>
    </div>
  );
}

/** 运维监控：健康检查 / 组件状态 / 入库进度 / MCP，每 3s 轮询 */
export default function OpsMonitor() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [ingest, setIngest] = useState<IngestStatus | null>(null);
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [mcp, setMcp] = useState<McpStatus | null>(null);
  const [tools, setTools] = useState<McpTool[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async (manual = false) => {
    if (manual) setLoading(true);
    const [h, ing, ov, ms, tl] = await Promise.allSettled([
      opsApi.health(),
      opsApi.ingestProgress(),
      opsApi.overview(),
      mcpApi.status(),
      mcpApi.tools(),
    ]);
    if (h.status === 'fulfilled') setHealth(h.value);
    if (ing.status === 'fulfilled') setIngest(ing.value);
    if (ov.status === 'fulfilled') setOverview(ov.value as Record<string, unknown>);
    if (ms.status === 'fulfilled') setMcp(ms.value);
    if (tl.status === 'fulfilled') setTools(tl.value);
    if (manual) setLoading(false);
  };

  useEffect(() => {
    load();
    const timer = window.setInterval(() => load(), 3000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <span className="page-hero-title">运维监控</span>
        <Space>
          <span style={{ color: '#8c8c8c', fontSize: 12 }}>每 3 秒自动刷新</span>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => load(true)}>
            立即刷新
          </Button>
        </Space>
      </div>

      {health?.alerts?.length ? (
        <Alert
          type="warning"
          showIcon
          message={health.alerts.join('；')}
          style={{ marginBottom: 12 }}
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card className="enterprise-card" title="平台健康">
            <Space align="center" size={12}>
              <Tag
                color={health?.status === 'UP' ? 'green' : health?.status ? 'red' : 'default'}
                style={{ fontSize: 16, padding: '4px 12px' }}
              >
                {health?.status || '未知'}
              </Tag>
              <span className="stat-sub">
                {health?.checkedAt ? `检查时间 ${health.checkedAt}` : '等待首次检查'}
              </span>
            </Space>
            <div style={{ marginTop: 12 }}>
              <Table<ComponentRow>
                rowKey={(r) => r.name}
                size="small"
                pagination={false}
                dataSource={health?.components ?? []}
                columns={componentColumns}
                locale={{ emptyText: <Empty description="暂无组件状态" /> }}
              />
            </div>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card className="enterprise-card" title="入库进度">
            <Space align="center" size={12}>
              <Tag color={ingest?.running ? 'processing' : 'default'}>
                {ingest?.running ? '入库中' : '空闲'}
              </Tag>
              <span className="stat-sub">{ingest?.lastTime ? `上次 ${ingest.lastTime}` : '暂无记录'}</span>
            </Space>
            <pre
              style={{
                marginTop: 12,
                maxHeight: 200,
                overflow: 'auto',
                background: '#fafafa',
                padding: 12,
                borderRadius: 8,
                fontSize: 12,
              }}
            >
              {ingest?.lastResult ? JSON.stringify(ingest.lastResult, null, 2) : '暂无入库结果'}
            </pre>
          </Card>
          <Card className="enterprise-card" title="MCP 状态" style={{ marginTop: 16 }}>
            <Descriptions column={1} size="small">
              <Descriptions.Item label="连接状态">
                {mcp ? (
                  <Tag color={mcp.connected ? 'green' : 'red'}>
                    {mcp.connected ? '已连接' : '未连接'}
                  </Tag>
                ) : (
                  '-'
                )}
              </Descriptions.Item>
              <Descriptions.Item label="传输方式">{mcp?.transport || '-'}</Descriptions.Item>
              <Descriptions.Item label="服务">{mcp?.server || '-'}</Descriptions.Item>
              <Descriptions.Item label="工具数">{tools.length}</Descriptions.Item>
              {mcp?.lastError ? (
                <Descriptions.Item label="最近错误">
                  <span style={{ color: '#cf1322' }}>{mcp.lastError}</span>
                </Descriptions.Item>
              ) : null}
            </Descriptions>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={14}>
          <Card title="MCP 工具列表" className="enterprise-card">
            <List
              dataSource={tools}
              locale={{ emptyText: <Empty description="暂无 MCP 工具" /> }}
              renderItem={(t) => (
                <List.Item>
                  <List.Item.Meta title={t.name} description={t.description || '暂无描述'} />
                </List.Item>
              )}
            />
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="运维概览" className="enterprise-card">
            {overview && Object.keys(overview).length ? (
              <Descriptions column={1} size="small" bordered>
                {Object.entries(overview).map(([k, v]) => (
                  <Descriptions.Item label={k} key={k}>
                    {typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? '-')}
                  </Descriptions.Item>
                ))}
              </Descriptions>
            ) : (
              <Empty description="暂无概览数据" />
            )}
          </Card>
        </Col>
      </Row>

      <AiMetricsPanel />
    </div>
  );
}
