import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Collapse,
  Drawer,
  Empty,
  Input,
  Segmented,
  Space,
  Table,
  Tag,
  Timeline,
  message,
  Col,
  Row,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { agentApi, streamAgent } from '../api';
import type { AgentGraph, AgentRun, AgentRunEvent, TraceEvent } from '../api/types';

/** 把后端 payload（JSON 字符串）展开为时间线事件 */
function decodeRunEvent(e: AgentRunEvent): TraceEvent {
  if (!e.payload) {
    return { type: e.eventType, agent: e.node };
  }
  try {
    const p = JSON.parse(e.payload) as TraceEvent & { text?: string };
    return {
      ...p,
      type: p.type ?? e.eventType,
      agent: p.agent ?? e.node,
      content: p.content ?? p.text,
    };
  } catch {
    return { type: e.eventType, agent: e.node };
  }
}


const MODES = [
  { label: '快速', value: 'fast' },
  { label: '深度', value: 'deep' },
];

const runColumns: ColumnsType<AgentRun> = [
  { title: 'Run ID', dataIndex: 'runId', key: 'runId', ellipsis: true },
  { title: '任务', dataIndex: 'task', key: 'task', ellipsis: true },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: AgentRun['status']) => (
      <Tag color={s === 'SUCCESS' ? 'green' : s === 'FAILED' ? 'red' : 'blue'}>{s || '-'}</Tag>
    ),
  },
  { title: '模式', dataIndex: 'mode', key: 'mode' },
  { title: '创建时间', dataIndex: 'createTime', key: 'createTime' },
];

/** Agent 协作：关系图 + 任务协作 + 历史运行 */
export default function Agents() {
  const [graph, setGraph] = useState<AgentGraph>({ nodes: [], edges: [] });
  const [task, setTask] = useState('');
  const [mode, setMode] = useState<'fast' | 'deep'>('fast');
  const [running, setRunning] = useState(false);
  const [answer, setAnswer] = useState('');
  const [traces, setTraces] = useState<TraceEvent[]>([]);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [detail, setDetail] = useState<AgentRun | null>(null);
  const [detailEvents, setDetailEvents] = useState<TraceEvent[]>([]);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const loadGraph = async () => {
    try {
      setGraph(await agentApi.graph());
    } catch {
      // 拦截器已提示
    }
  };

  const loadRuns = async (p = 1) => {
    try {
      const data = await agentApi.runs({ page: p, size: 10 });
      setRuns(data.records);
      setTotal(data.total);
    } catch {
      // 拦截器已提示
    }
  };

  useEffect(() => {
    loadGraph();
    loadRuns(page);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const start = async () => {
    if (!task.trim() || running) return;
    setRunning(true);
    setAnswer('');
    setTraces([]);
    try {
      await streamAgent(
        { task: task.trim(), mode },
        {
          onToken: (t) => setAnswer((prev) => prev + t),
          onTool: (name, content) =>
            setTraces((prev) => [...prev, { type: 'tool', name, content }]),
          onEvent: (p) =>
            setTraces((prev) => [...prev, { type: 'event', content: JSON.stringify(p) }]),
          onDone: (a) => setAnswer(a || '（无返回内容）'),
          onError: (m) => message.error(m),
        }
      );
      loadRuns(1);
      setPage(1);
    } catch {
      // 已提示
    } finally {
      setRunning(false);
    }
  };

  const openDetail = async (run: AgentRun) => {
    setDetail(run);
    setDetailEvents([]);
    setDrawerOpen(true);
    try {
      const d = await agentApi.runDetail(run.runId);
      setDetail(d.run);
      setDetailEvents(d.events.map((e) => decodeRunEvent(e)));
    } catch {
      // 拦截器已提示
    }
  };

  const graphOption = {
    tooltip: { trigger: 'item' as const },
    series: [
      {
        type: 'graph' as const,
        layout: 'force' as const,
        roam: true,
        label: { show: true },
        force: { repulsion: 220, edgeLength: 120 },
        data: graph.nodes.map((n) => ({ id: n.id, name: n.label, value: n.desc ?? '' })),
        links: graph.edges.map((e) => ({
          source: e.from,
          target: e.to,
          label: { show: !!e.when, formatter: e.when ?? '' },
        })),
        lineStyle: { curveness: 0.12 },
      },
    ],
  } as EChartsOption;

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">Agent 协作</span>
      </div>
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card
            title="Agent 关系图"
            className="enterprise-card"
            extra={
              <Button size="small" icon={<ReloadOutlined />} onClick={loadGraph}>
                刷新
              </Button>
            }
          >
            {graph.nodes.length ? (
              <ReactECharts option={graphOption} style={{ height: 320 }} />
            ) : (
              <Empty description="暂无 Agent 图数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="发起协作" className="enterprise-card">
            <Space style={{ marginBottom: 8 }}>
              <span>模式</span>
              <Segmented
                value={mode}
                options={MODES}
                onChange={(v) => setMode(v as 'fast' | 'deep')}
              />
            </Space>
            <Input.TextArea
              value={task}
              onChange={(e) => setTask(e.target.value)}
              placeholder="输入任务目标，例如：查询 XX 型号的现货与报价，并生成销售话术"
              autoSize={{ minRows: 3, maxRows: 6 }}
            />
            <div style={{ marginTop: 12 }}>
              <Button
                type="primary"
                icon={<PlayCircleOutlined />}
                loading={running}
                disabled={!task.trim()}
                onClick={start}
              >
                发起协作
              </Button>
            </div>
            {answer || traces.length ? (
              <div style={{ marginTop: 16 }}>
                <Card size="small" title="协作结果">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{answer}</ReactMarkdown>
                  {traces.length ? (
                    <Collapse
                      size="small"
                      items={[
                        {
                          key: 't',
                          label: `工具 / 事件（${traces.length}）`,
                          children: (
                            <div style={{ maxHeight: 240, overflow: 'auto' }}>
                              {traces.map((t, i) => (
                                <div key={i} style={{ marginBottom: 8 }}>
                                  <Space size={6}>
                                    <Tag color="blue">{t.type || 'event'}</Tag>
                                    {t.agent ? <Tag color="geekblue">{t.agent}</Tag> : null}
                                    {t.name ? <b>{t.name}</b> : null}
                                  </Space>
                                  <pre
                                    style={{
                                      margin: '4px 0 0',
                                      whiteSpace: 'pre-wrap',
                                      fontSize: 12,
                                      color: '#595959',
                                    }}
                                  >
                                    {t.content || JSON.stringify(t.data ?? {})}
                                  </pre>
                                </div>
                              ))}
                            </div>
                          ),
                        },
                      ]}
                    />
                  ) : null}
                </Card>
              </div>
            ) : null}
          </Card>
        </Col>
      </Row>

      <Card title="历史运行" className="enterprise-card" style={{ marginTop: 16 }}>
        <Table<AgentRun>
          rowKey="runId"
          dataSource={runs}
          columns={[
            ...runColumns,
            {
              title: '操作',
              key: 'action',
              render: (_, r) => (
                <Button type="link" size="small" onClick={() => openDetail(r)}>
                  详情
                </Button>
              ),
            },
          ]}
          pagination={{
            current: page,
            pageSize: 10,
            total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p) => {
              setPage(p);
              loadRuns(p);
            },
          }}
        />
      </Card>

      <Drawer
        title={`运行详情 ${detail?.runId ?? ''}`}
        width={560}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      >
        <Space direction="vertical" style={{ width: '100%' }}>
          <div>
            <Tag
              color={
                detail?.status === 'SUCCESS'
                  ? 'green'
                  : detail?.status === 'FAILED'
                    ? 'red'
                    : 'blue'
              }
            >
              {detail?.status || '-'}
            </Tag>
            <span style={{ marginLeft: 8 }}>{detail?.task}</span>
          </div>
          {detail?.answer ? (
            <Card size="small" title="答案">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{detail.answer}</ReactMarkdown>
            </Card>
          ) : null}
          <div>
            <div style={{ fontWeight: 600, marginBottom: 8 }}>事件时间线</div>
            {detailEvents.length ? (
              <Timeline
                items={detailEvents.map((e, i) => ({
                  key: i,
                  color: e.type === 'tool' ? 'blue' : 'gray',
                  children: (
                    <div>
                      <Space size={6}>
                        <Tag>{e.type || 'event'}</Tag>
                        {e.agent ? <Tag color="geekblue">{e.agent}</Tag> : null}
                        {e.name ? <b>{e.name}</b> : null}
                      </Space>
                      <pre
                        style={{
                          margin: '4px 0 0',
                          whiteSpace: 'pre-wrap',
                          fontSize: 12,
                          color: '#595959',
                        }}
                      >
                        {e.content || JSON.stringify(e.data ?? {})}
                      </pre>
                    </div>
                  ),
                }))}
              />
            ) : (
              <Empty description="暂无事件轨迹" />
            )}
          </div>
        </Space>
      </Drawer>
    </div>
  );
}
