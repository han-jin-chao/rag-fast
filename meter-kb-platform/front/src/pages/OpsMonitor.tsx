import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  Progress,
  Row,
  Space,
  Statistic,
  Steps,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { StepsProps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import { opsApi } from '../api';
import { getMetricsSummary } from '../api/metricsViz';
import type { MetricSample, MetricsSummary } from '../api/metricsViz';

/** 组件健康状态 */
interface ComponentItem {
  name: string;
  status: 'up' | 'down' | 'degraded' | string;
  latencyMs: number | null;
  detail: string;
}

const STATUS_META: Record<string, { color: string; label: string }> = {
  up: { color: '#52c41a', label: '正常' },
  down: { color: '#ff4d4f', label: '不可用' },
  degraded: { color: '#fa8c16', label: '降级' },
};

const OVERALL_META: Record<string, { color: string; label: string }> = {
  healthy: { color: 'green', label: '整体健康' },
  degraded: { color: 'orange', label: '部分降级' },
  down: { color: 'red', label: '存在故障' },
};

// ============================ AI 指标解析工具 ============================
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

/** 运维监控：健康检查 / 入库进度 / 平台总览，每 3 秒轮询 */
export default function OpsMonitor() {
  const [health, setHealth] = useState<Record<string, any> | null>(null);
  const [progress, setProgress] = useState<Record<string, any> | null>(null);
  const [overview, setOverview] = useState<Record<string, any> | null>(null);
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
        setHealth(h);
        setProgress(p);
        setOverview(o);
      } catch {
        // 拦截器已提示；下一轮继续尝试
      }
    };

    tick();
    timer = window.setInterval(tick, 3000);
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
        // 网络/服务不可用时静默降级，下一轮继续尝试
      }
    };

    tick();
    timer = window.setInterval(tick, 5000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  const overallMeta = OVERALL_META[health?.overall || 'healthy'] || OVERALL_META.healthy;

  /** 入库阶段映射到 Steps 索引与状态 */
  const stageIndexMap: Record<string, number> = {
    idle: 0,
    parse: 0,
    index: 1,
    done: 2,
    error: 2,
  };
  const stage = progress?.stage || 'idle';
  const stepCurrent = stageIndexMap[stage] ?? 0;
  const stepStatus =
    stage === 'error' ? 'error' : stage === 'done' ? 'finish' : progress?.running ? 'process' : 'wait';
  const percent =
    progress && progress.total > 0
      ? Math.min(Math.round((progress.parsed / progress.total) * 100), 100)
      : stage === 'done'
        ? 100
        : 0;

  // ============================ AI 指标派生数据 ============================
  const metricsList = metrics?.metrics ?? [];
  const aiAvailable = metrics?.available ?? false;

  /** 检索延迟分布（Histogram 桶 → 柱状图） */
  const retrievalOption = useMemo(() => {
    const { labels, counts } = histogramBuckets(metricsList, 'kb_retrieval_latency_ms');
    return {
      tooltip: { trigger: 'axis' as const },
      grid: { left: 48, right: 20, top: 24, bottom: 40 },
      xAxis: { type: 'category' as const, name: 'ms', data: labels },
      yAxis: { type: 'value' as const, minInterval: 1 },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 36,
          itemStyle: { color: '#1677ff', borderRadius: [4, 4, 0, 0] },
          data: counts,
        },
      ],
    };
  }, [metrics]);

  /** LLM 调用次数（按 model） */
  const llmCallsOption = useMemo(() => {
    const data = counterByLabel(metricsList, 'kb_llm_calls_total', 'model');
    return {
      tooltip: { trigger: 'axis' as const },
      grid: { left: 48, right: 20, top: 24, bottom: 40 },
      xAxis: { type: 'category' as const, data: data.map((d) => d.name) },
      yAxis: { type: 'value' as const, minInterval: 1 },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 42,
          itemStyle: { color: '#13c2c2', borderRadius: [4, 4, 0, 0] },
          data: data.map((d) => d.value),
        },
      ],
    };
  }, [metrics]);

  /** Token 消耗（按 model，饼图） */
  const tokenOption = useMemo(() => {
    const data = tokensByModel(metricsList);
    return {
      tooltip: { trigger: 'item' as const, formatter: '{b}: {c} ({d}%)' },
      legend: { type: 'scroll' as const, bottom: 0 },
      series: [
        {
          type: 'pie' as const,
          radius: ['40%', '66%'],
          center: ['50%', '44%'],
          avoidLabelOverlap: true,
          itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
          label: { show: false },
          data: data.map((d) => ({ name: d.name, value: d.value })),
        },
      ],
    };
  }, [metrics]);

  /** 工具调用次数 / 失败（按工具名，分组柱状图） */
  const toolOption = useMemo(() => {
    const stats = toolStats(metricsList);
    return {
      tooltip: { trigger: 'axis' as const },
      legend: { data: ['调用次数', '失败次数'], top: 0 },
      grid: { left: 48, right: 20, top: 32, bottom: 40 },
      xAxis: { type: 'category' as const, data: stats.map((s) => s.name) },
      yAxis: { type: 'value' as const, minInterval: 1 },
      series: [
        {
          name: '调用次数',
          type: 'bar' as const,
          barMaxWidth: 30,
          itemStyle: { color: '#1677ff', borderRadius: [4, 4, 0, 0] },
          data: stats.map((s) => s.calls),
        },
        {
          name: '失败次数',
          type: 'bar' as const,
          barMaxWidth: 30,
          itemStyle: { color: '#ff4d4f', borderRadius: [4, 4, 0, 0] },
          data: stats.map((s) => s.failures),
        },
      ],
    };
  }, [metrics]);

  /** 请求错误率仪表盘（0~1） */
  const errorRateOption = useMemo(
    () => ({
      series: [
        {
          type: 'gauge' as const,
          min: 0,
          max: 1,
          progress: { show: true, width: 16 },
          axisLine: { lineStyle: { width: 16 } },
          axisTick: { show: false },
          splitLine: { length: 8, distance: 0 },
          axisLabel: { distance: 16, formatter: (v: number) => `${Math.round(v * 100)}%` },
          pointer: { length: '58%' },
          detail: {
            valueAnimation: true,
            formatter: (v: number) => `${(v * 100).toFixed(2)}%`,
            fontSize: 20,
          },
          title: { show: false },
          data: [{ value: metrics?.requests?.errorRate ?? 0 }],
        },
      ],
    }),
    [metrics],
  );

  const componentColumns: ColumnsType<ComponentItem> = [
    { title: '组件', dataIndex: 'name', width: 140 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => {
        const meta = STATUS_META[v] || { color: '#8c8c8c', label: v };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '延迟(ms)',
      dataIndex: 'latencyMs',
      width: 110,
      render: (v: number | null) => (v == null ? '-' : v),
    },
    { title: '详情', dataIndex: 'detail', ellipsis: true },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">运维监控</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            全链路健康检查与入库进度，每 3 秒自动刷新。
            {health?.checkedAt ? ` 最近检查：${health.checkedAt}` : ''}
          </Typography.Text>
          <div>
            <Tag color={overallMeta.color} style={{ fontSize: 14, padding: '4px 12px' }}>
              {overallMeta.label}
            </Tag>
          </div>
        </Space>
      </Card>

      {health?.alerts && health.alerts.length > 0 && (
        <Card title="告警" className="enterprise-card">
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            {health.alerts.map((a: string, i: number) => (
              <Alert key={i} type="error" showIcon message={a} />
            ))}
          </Space>
        </Card>
      )}

      <Card title="组件健康" className="enterprise-card">
        <Row gutter={[16, 16]}>
          {(health?.components || []).map((c: ComponentItem) => {
            const meta = STATUS_META[c.status] || { color: '#8c8c8c', label: c.status };
            return (
              <Col xs={24} sm={12} lg={8} key={c.name}>
                <Card
                  size="small"
                  style={{ borderTop: `3px solid ${meta.color}` }}
                >
                  <Space direction="vertical" size={4} style={{ width: '100%' }}>
                    <Space style={{ justifyContent: 'space-between', width: '100%' }}>
                      <Typography.Text strong>{c.name}</Typography.Text>
                      <Tag color={meta.color}>{meta.label}</Tag>
                    </Space>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      延迟：{c.latencyMs == null ? '-' : `${c.latencyMs} ms`}
                    </Typography.Text>
                    <Typography.Text
                      type="secondary"
                      style={{ fontSize: 12 }}
                      ellipsis={{ tooltip: c.detail }}
                    >
                      {c.detail}
                    </Typography.Text>
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>
        <Table
          rowKey="name"
          size="small"
          style={{ marginTop: 16 }}
          columns={componentColumns}
          dataSource={health?.components || []}
          pagination={false}
          locale={{ emptyText: '暂无健康数据' }}
        />
      </Card>

      <Card title="入库进度" className="enterprise-card">
        <Steps
          current={stepCurrent}
          status={stepStatus as StepsProps['status']}
          items={[{ title: '解析文档' }, { title: '构建索引' }, { title: '完成' }]}
        />
        <div style={{ marginTop: 16 }}>
          <Space style={{ justifyContent: 'space-between', width: '100%' }}>
            <Typography.Text>
              {progress?.stageText || '空闲'}
              {progress?.running ? '（进行中）' : ''}
            </Typography.Text>
            <Typography.Text type="secondary">
              已解析 {progress?.parsed ?? 0} / {progress?.total ?? 0}
            </Typography.Text>
          </Space>
          <Progress
            percent={percent}
            status={stage === 'error' ? 'exception' : stage === 'done' ? 'success' : 'active'}
          />
          {progress?.message && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {progress.message}
            </Typography.Text>
          )}
          {progress?.files && progress.files.length > 0 && (
            <Space wrap style={{ marginTop: 12 }}>
              {progress.files.map((f: string | { fileName?: string; name?: string }, i: number) => (
                <Tag key={i} color="blue">
                  {typeof f === 'string' ? f : f.fileName || f.name || JSON.stringify(f)}
                </Tag>
              ))}
            </Space>
          )}
        </div>
      </Card>

      <Card title="平台总览" className="enterprise-card">
        <Row gutter={16}>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="文档文件数" value={overview?.documents?.files ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="向量块总数" value={overview?.documents?.chunks ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="今日 Token" value={overview?.tokens?.today ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="评测批次" value={overview?.evalRuns ?? 0} />
            </Card>
          </Col>
        </Row>
      </Card>

      <Card
        title="AI 指标"
        className="enterprise-card"
        extra={
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            每 5 秒自动刷新
            {metrics?.uptimeSeconds != null ? ` · 运行 ${Math.round(metrics.uptimeSeconds)}s` : ''}
          </Typography.Text>
        }
      >
        {!aiAvailable ? (
          <Empty
            description={
              metrics
                ? 'Prometheus 指标不可用（prometheus_client 未安装，服务降级运行）'
                : '暂无 AI 指标数据'
            }
          />
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {/* KPI：TTFT P50/P95 + 请求错误率 */}
            <Row gutter={16}>
              <Col xs={24} sm={12} lg={6}>
                <Card size="small">
                  <Statistic
                    title="TTFT P50"
                    value={metrics?.ttft?.p50 ?? 0}
                    precision={1}
                    suffix="ms"
                  />
                </Card>
              </Col>
              <Col xs={24} sm={12} lg={6}>
                <Card size="small">
                  <Statistic
                    title="TTFT P95"
                    value={metrics?.ttft?.p95 ?? 0}
                    precision={1}
                    suffix="ms"
                  />
                </Card>
              </Col>
              <Col xs={24} sm={12} lg={6}>
                <Card size="small">
                  <Statistic
                    title="TTFT 均值"
                    value={metrics?.ttft?.avg ?? 0}
                    precision={1}
                    suffix="ms"
                  />
                </Card>
              </Col>
              <Col xs={24} sm={12} lg={6}>
                <Card size="small">
                  <Statistic
                    title="请求错误率"
                    value={(metrics?.requests?.errorRate ?? 0) * 100}
                    precision={2}
                    suffix="%"
                    valueStyle={{
                      color: (metrics?.requests?.errorRate ?? 0) > 0.05 ? '#ff4d4f' : undefined,
                    }}
                  />
                </Card>
              </Col>
            </Row>

            <Row gutter={[16, 16]}>
              <Col xs={24} lg={12}>
                <Card size="small" title="检索延迟分布">
                  <ReactECharts option={retrievalOption} style={{ height: 260 }} notMerge />
                </Card>
              </Col>
              <Col xs={24} lg={12}>
                <Card size="small" title="LLM 调用次数（按模型）">
                  <ReactECharts option={llmCallsOption} style={{ height: 260 }} notMerge />
                </Card>
              </Col>
              <Col xs={24} lg={12}>
                <Card size="small" title="Token 消耗（按模型）">
                  <ReactECharts option={tokenOption} style={{ height: 260 }} notMerge />
                </Card>
              </Col>
              <Col xs={24} lg={12}>
                <Card size="small" title="工具调用次数 / 失败">
                  <ReactECharts option={toolOption} style={{ height: 260 }} notMerge />
                </Card>
              </Col>
              <Col xs={24} lg={12}>
                <Card size="small" title="请求错误率">
                  <ReactECharts option={errorRateOption} style={{ height: 260 }} notMerge />
                </Card>
              </Col>
            </Row>
          </Space>
        )}
      </Card>
    </Space>
  );
}
