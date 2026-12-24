import { useEffect, useMemo, useState } from 'react';
import { Button, Card, Col, Empty, Row, Select, Space, Table, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getRecentTraces } from '../api/traceViz';
import type { TraceRecord, TraceSpan } from '../api/traceViz';

/** 节点标签：名称 + 耗时 / token / 评审结果 */
function spanLabel(s: TraceSpan): string {
  const parts = [s.name];
  if (s.latencyMs != null) parts.push(`${s.latencyMs}ms`);
  if (s.tokens != null) parts.push(`${s.tokens}tok`);
  if (s.ok != null) parts.push(s.ok ? '通过' : '返工');
  return parts.join(' · ');
}

/** ECharts tree 节点 */
interface TreeNode {
  name: string;
  children?: TreeNode[];
}

/** span 树 → ECharts tree 数据 */
function toTreeNode(s: TraceSpan): TreeNode {
  return { name: spanLabel(s), children: (s.children ?? []).map(toTreeNode) };
}

/** 遍历 span 树，收集评审结果与 token */
function collect(s: TraceSpan, acc: { reviews: boolean[]; tokens: number[] }) {
  if (s.name === 'review' && s.ok != null) acc.reviews.push(s.ok);
  if (s.tokens != null) acc.tokens.push(s.tokens);
  (s.children ?? []).forEach((c) => collect(c, acc));
}

/** 由一条轨迹构建 ECharts tree 配置 */
function buildTreeOption(rec: TraceRecord): EChartsOption {
  return {
    tooltip: { trigger: 'item', triggerOn: 'mousemove' },
    series: [
      {
        type: 'tree',
        data: (rec.spans ?? []).map(toTreeNode),
        top: 24,
        left: 150,
        bottom: 24,
        right: 230,
        symbolSize: 9,
        initialTreeDepth: 3,
        label: { position: 'left', align: 'right', fontSize: 12, color: '#1f1f1f' },
        leaves: { label: { position: 'right', align: 'left' } },
        emphasis: { focus: 'descendant' },
        expandAndCollapse: true,
        animationDuration: 400,
        lineStyle: { width: 1.6, curveness: 0.5, color: '#91caff' },
        itemStyle: { color: '#1677ff' },
      },
    ],
  } as EChartsOption;
}

/** Agent 调用轨迹可视化：KPI 卡 + supervisor→service/review/finalize 调用树 + 轨迹明细 */
export function TracePage() {
  const [records, setRecords] = useState<TraceRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [runId, setRunId] = useState<string>('');

  const load = async () => {
    setLoading(true);
    try {
      const data = (await getRecentTraces()) ?? [];
      setRecords(data);
      setRunId((prev) =>
        data.length && !data.some((r) => r.runId === prev) ? data[0].runId : prev
      );
    } catch {
      // 网络异常：保留上次数据
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const selected = useMemo(
    () => records.find((r) => r.runId === runId) ?? records[0],
    [records, runId]
  );

  const kpi = useMemo(() => {
    const durations = records.map((r) => r.durationMs ?? 0).filter((d) => d > 0);
    const acc = { reviews: [] as boolean[], tokens: [] as number[] };
    records.forEach((r) => (r.spans ?? []).forEach((s) => collect(s, acc)));
    const avgDuration = durations.length
      ? durations.reduce((a, b) => a + b, 0) / durations.length
      : 0;
    const passRate = acc.reviews.length
      ? acc.reviews.filter(Boolean).length / acc.reviews.length
      : 0;
    const avgTokens = acc.tokens.length
      ? Math.round(acc.tokens.reduce((a, b) => a + b, 0) / acc.tokens.length)
      : 0;
    return { avgDuration, passRate, avgTokens, reviewCount: acc.reviews.length };
  }, [records]);

  const treeOption = useMemo(() => (selected ? buildTreeOption(selected) : null), [selected]);

  const columns: ColumnsType<TraceRecord> = [
    { title: 'Run ID', dataIndex: 'runId', key: 'runId', ellipsis: true },
    { title: '问题 / 任务', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: '开始时间', dataIndex: 'startedAt', key: 'startedAt', width: 170 },
    {
      title: '总耗时',
      dataIndex: 'durationMs',
      key: 'durationMs',
      width: 110,
      render: (v: number) => (v ? `${v} ms` : '-'),
    },
    {
      title: '来源',
      dataIndex: 'sample',
      key: 'sample',
      width: 90,
      render: (v: boolean) => (v ? <Tag color="orange">样例</Tag> : <Tag color="green">真实</Tag>),
    },
    {
      title: '操作',
      key: 'action',
      width: 100,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => setRunId(r.runId)}>
          查看
        </Button>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <span className="page-hero-title">Agent 调用轨迹</span>
        <Space>
          <span style={{ color: '#8c8c8c', fontSize: 12 }}>最近 {records.length} 条</span>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新
          </Button>
        </Space>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <div className="stat-label">平均耗时</div>
            <div className="stat-value">
              {kpi.avgDuration ? `${Math.round(kpi.avgDuration)} ms` : '-'}
            </div>
            <div className="stat-sub">全部轨迹运行耗时均值</div>
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <div className="stat-label">评审通过率</div>
            <div className="stat-value">
              {kpi.reviewCount ? `${(kpi.passRate * 100).toFixed(0)}%` : '-'}
            </div>
            <div className="stat-sub">共 {kpi.reviewCount} 次评审</div>
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card">
            <div className="stat-label">平均 Token</div>
            <div className="stat-value">{kpi.avgTokens || '-'}</div>
            <div className="stat-sub">各 Agent 调用 token 均值</div>
          </Card>
        </Col>
      </Row>

      <Card
        title="调用轨迹树（supervisor → service / review / finalize）"
        className="enterprise-card"
        style={{ marginTop: 16 }}
        extra={
          records.length > 1 ? (
            <Select
              size="small"
              style={{ width: 260 }}
              value={selected?.runId}
              onChange={(v) => setRunId(v)}
              options={records.map((r) => ({
                value: r.runId,
                label: `${r.runId} · ${(r.question || '').slice(0, 16)}`,
              }))}
            />
          ) : null
        }
      >
        {treeOption ? (
          <ReactECharts option={treeOption} style={{ height: 360 }} />
        ) : (
          <Empty description="暂无轨迹数据" />
        )}
      </Card>

      <Card title="轨迹明细" className="enterprise-card" style={{ marginTop: 16 }}>
        <Table<TraceRecord>
          rowKey="runId"
          size="small"
          loading={loading}
          dataSource={records}
          columns={columns}
          pagination={false}
          locale={{ emptyText: <Empty description="暂无轨迹数据" /> }}
        />
      </Card>
    </div>
  );
}

export default TracePage;