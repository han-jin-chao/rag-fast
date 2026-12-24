import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import { getRecentTraces } from '../api/traceViz';
import type { TraceRecord } from '../api/traceViz';

/** 由单条轨迹构造 ECharts tree 数据（根为整轮调用，子节点为 agent→model/tool） */
function buildTree(trace: TraceRecord) {
  return {
    name: `${trace.question}（${trace.durationMs}ms）`,
    children: trace.spans.map((span) => ({
      name: span.name,
      children: (span.children || []).map((child) =>
        child.name === 'tool'
          ? {
              name: `tool:${child.tool ?? 'search_meter_kb'} ${child.latencyMs ?? 0}ms ${
                child.ok ? '✓成功' : '✗失败'
              }`,
            }
          : {
              name: `${child.name} ${child.latencyMs ?? 0}ms${
                child.tokens != null ? ` ${child.tokens}tok` : ''
              }`,
            },
      ),
    })),
  };
}

/** Agent 调用轨迹可视化：KPI 概览 + agent→model/tool 调用树 + 分步明细 */
export function TracePage() {
  const [traces, setTraces] = useState<TraceRecord[]>([]);
  const [sample, setSample] = useState(false);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        const res = await getRecentTraces(20);
        if (cancelled) return;
        setTraces(res.traces || []);
        setSample(!!res.sample);
        setSelected(0);
      } catch {
        // 网络异常静默，保留空态展示
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** 顶部 KPI：平均耗时 / 工具调用成功率 / 平均 token */
  const kpi = useMemo(() => {
    const totalDur = traces.reduce((s, t) => s + (t.durationMs || 0), 0);
    const avgDur = traces.length ? Math.round(totalDur / traces.length) : 0;
    let toolTotal = 0;
    let toolOk = 0;
    let tokenTotal = 0;
    let tokenCount = 0;
    traces.forEach((t) =>
      t.spans.forEach((span) =>
        (span.children || []).forEach((c) => {
          if (c.name === 'tool') {
            toolTotal += 1;
            if (c.ok) toolOk += 1;
          }
          if (c.name === 'model' && typeof c.tokens === 'number') {
            tokenTotal += c.tokens;
            tokenCount += 1;
          }
        }),
      ),
    );
    const toolRate = toolTotal ? Math.round((toolOk / toolTotal) * 1000) / 10 : 0;
    const avgTokens = tokenCount ? Math.round(tokenTotal / tokenCount) : 0;
    return { avgDur, toolRate, avgTokens };
  }, [traces]);

  const current = traces[selected];

  const treeOption = useMemo(
    () => ({
      tooltip: { trigger: 'item', triggerOn: 'mousemove' },
      series: [
        {
          type: 'tree',
          data: current ? [buildTree(current)] : [],
          top: '10%',
          left: '14%',
          bottom: '10%',
          right: '30%',
          symbol: 'circle',
          symbolSize: 14,
          orient: 'LR',
          expandAndCollapse: false,
          initialTreeDepth: -1,
          label: { position: 'right', verticalAlign: 'middle', align: 'left', fontSize: 12 },
          leaves: { label: { position: 'right', verticalAlign: 'middle', align: 'left', fontSize: 12 } },
          lineStyle: { color: '#91caff', width: 1.5 },
          emphasis: { focus: 'descendant' },
        },
      ],
    }),
    [current],
  );

  /** 分步明细行：展开 selected 轨迹的每个 model / tool 步骤 */
  const spanRows = useMemo(() => {
    if (!current) return [];
    const rows: Array<Record<string, unknown>> = [];
    current.spans.forEach((span, si) =>
      (span.children || []).forEach((c, ci) =>
        rows.push({
          key: `${si}-${ci}`,
          step: `${si + 1}.${ci + 1}`,
          kind: c.name,
          latency: c.latencyMs ?? null,
          tokens: c.tokens ?? null,
          tool: c.tool ?? '-',
          ok: c.ok,
        }),
      ),
    );
    return rows;
  }, [current]);

  const spanColumns: ColumnsType<Record<string, unknown>> = [
    { title: '步骤', dataIndex: 'step', width: 80 },
    {
      title: '类型',
      dataIndex: 'kind',
      width: 100,
      render: (v: string) => <Tag color={v === 'tool' ? 'gold' : 'geekblue'}>{v}</Tag>,
    },
    {
      title: '耗时(ms)',
      dataIndex: 'latency',
      width: 110,
      render: (v: number | null) => (v == null ? '-' : v),
    },
    {
      title: 'Token',
      dataIndex: 'tokens',
      width: 100,
      render: (v: number | null) => (v == null ? '-' : v),
    },
    { title: '工具', dataIndex: 'tool', width: 160 },
    {
      title: '状态',
      dataIndex: 'ok',
      width: 90,
      render: (v: boolean | undefined) => {
        if (v === undefined) return '-';
        return <Tag color={v ? 'green' : 'red'}>{v ? '成功' : '失败'}</Tag>;
      },
    },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">Agent 调用轨迹</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            可视化最近若干次 Agent 调用的 agent → model / tool 调用树，含每步耗时、token 与成功状态。
          </Typography.Text>
          {sample && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: 8 }}
              message="当前为最近评测 run 生成的样例轨迹（sample=true），接入真实 Agent 埋点后将展示真实调用数据。"
            />
          )}
        </Space>
      </Card>

      <Row gutter={16}>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <Statistic title="平均耗时 (ms)" value={kpi.avgDur} />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <Statistic title="工具调用成功率" value={kpi.toolRate} suffix="%" precision={1} />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <Statistic title="平均 Token" value={kpi.avgTokens} />
          </Card>
        </Col>
      </Row>

      <Card
        title="调用树"
        className="enterprise-card"
        extra={
          traces.length > 0 ? (
            <Select
              size="small"
              style={{ width: 260 }}
              value={selected}
              onChange={setSelected}
              options={traces.map((t, i) => ({
                value: i,
                label: `${t.startedAt ? new Date(t.startedAt).toLocaleString('zh-CN') : `轨迹 ${i + 1}`} · ${t.durationMs}ms`,
              }))}
            />
          ) : null
        }
      >
        <Spin spinning={loading}>
          {current ? (
            <ReactECharts option={treeOption} style={{ height: 360 }} notMerge />
          ) : (
            <Empty description="暂无轨迹数据" />
          )}
        </Spin>
      </Card>

      <Card title="分步明细" className="enterprise-card">
        <Table<Record<string, unknown>>
          rowKey="key"
          size="small"
          columns={spanColumns}
          dataSource={spanRows}
          pagination={false}
          locale={{ emptyText: '暂无轨迹数据' }}
        />
      </Card>
    </Space>
  );
}

export default TracePage;