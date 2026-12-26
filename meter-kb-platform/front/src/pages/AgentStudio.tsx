import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Drawer,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Timeline,
  Typography,
  message,
} from 'antd';
import { PlayCircleOutlined, StopOutlined, SyncOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { ColumnsType } from 'antd/es/table';
import { agentApi, agentResumeStream, agentRunStream } from '../api';

/** 轨迹事件 */
interface AgentEvent {
  type: string;
  agent?: string;
  text?: string;
  ts?: number | string;
  when?: string;
  [key: string]: unknown;
}

/** Agent 图节点 */
interface AgentGraphNode {
  id: string;
  label?: string;
  desc?: string;
  [key: string]: unknown;
}

/** Agent 图边 */
interface AgentGraphEdge {
  from: string;
  to: string;
  when?: string;
}

/** Agent 运行记录 */
interface AgentRun {
  id?: string | number;
  status?: string;
  [key: string]: unknown;
}

/** 事件类型对应的 Timeline 颜色 */
const EVENT_COLORS: Record<string, string> = {
  dispatch: 'blue',
  agent_start: 'geekblue',
  agent_end: 'cyan',
  tool: 'gold',
  warn: 'orange',
  error: 'red',
  done: 'green',
  hitl_pending: 'volcano',
};

const EVENT_LABELS: Record<string, string> = {
  dispatch: '任务分发',
  agent_start: 'Agent 开始',
  agent_end: 'Agent 结束',
  tool: '工具调用',
  warn: '告警',
  error: '错误',
  done: '完成',
  hitl_pending: '等待人工确认',
};

/** 状态对应的 Tag 颜色 */
const statusColor = (s: string) =>
  s === 'ok' || s === 'DONE' ? 'green' : s === 'error' || s === 'FAILED' ? 'red' : 'orange';

/** 角色分工说明（使用指南用） */
const ROLE_GUIDE = [
  { name: '调度 Agent', desc: '解析任务、决定派发给谁、判断是否需要返工' },
  { name: '检索 Agent', desc: '并行检索知识库 + 联网搜索，聚合为带来源的证据包' },
  { name: '撰写 Agent', desc: '只依据证据生成结构化答案（结论 / 依据 / 来源）' },
  { name: '评审 Agent', desc: '对照证据做事实核查，未通过则退回返工（最多 3 次）' },
];

/** 示例任务：点击即可填入输入框 */
const EXAMPLE_TASKS = [
  '分析某型号电表黑屏故障的常见原因，并给出排查步骤',
  '对比国网与南网在电表通信协议上的主要差异',
  '梳理电表检定规程中关于误差限的要求，并列出依据文件',
  '某台区出现批量电表离线，给出排查思路与处理建议',
];

/** 把 SSE 事件规整为统一的轨迹事件结构 */
const normalizeEvent = (evt: Record<string, any>): AgentEvent => ({
  ...evt,
  type: evt.type,
  agent: evt.agent,
  text: evt.text,
  ts: evt.ts ?? Date.now(),
});

/** 渲染一条轨迹时间线 */
const renderTimeline = (items: AgentEvent[]) => (
  <Timeline
    items={items.map((it, idx) => ({
      key: idx,
      color: EVENT_COLORS[it.type] || 'gray',
      children: (
        <Space direction="vertical" size={2} style={{ width: '100%' }}>
          <Space size={8}>
            <Tag color={EVENT_COLORS[it.type] || 'gray'}>{EVENT_LABELS[it.type] || it.type}</Tag>
            {it.agent ? <Typography.Text strong>{it.agent}</Typography.Text> : null}
            {it.ts ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {typeof it.ts === 'number'
                  ? new Date(it.ts).toLocaleTimeString('zh-CN')
                  : String(it.ts)}
              </Typography.Text>
            ) : null}
          </Space>
          {it.text ? (
            <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 13 }}>
              {it.text}
            </div>
          ) : null}
        </Space>
      ),
    }))}
  />
);

/** 多 Agent 协作工作台：拓扑图 + 实时轨迹 + 历史记录 */
export default function AgentStudio() {
  const [graph, setGraph] = useState<Record<string, any> | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [task, setTask] = useState('');
  const [mode, setMode] = useState<'fast' | 'deep'>('deep');
  const [running, setRunning] = useState(false);
  const [timeline, setTimeline] = useState<AgentEvent[]>([]);
  const [answer, setAnswer] = useState('');
  const [usage, setUsage] = useState<Record<string, any> | null>(null);
  /** 人工闸门：图在 interrupt() 处挂起，等用户确认后续跑 */
  const [hitl, setHitl] = useState<{ threadId: string; payload: any } | null>(null);

  const [drawerRunId, setDrawerRunId] = useState<string | null>(null);
  const [drawerRun, setDrawerRun] = useState<any>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  const loadGraph = useCallback(async () => {
    try {
      setGraph(await agentApi.graph());
    } catch {
      // 拦截器已提示
    }
  }, []);

  const loadRuns = useCallback(async () => {
    try {
      setRuns(await agentApi.runs(20));
    } catch {
      // 拦截器已提示
    }
  }, []);

  useEffect(() => {
    loadGraph();
    loadRuns();
  }, [loadGraph, loadRuns]);

  // 卸载时中断进行中的 SSE，避免内存泄漏
  useEffect(() => () => abortRef.current?.abort(), []);

  /** 工作流拓扑图配置 */
  const graphOption = useMemo(() => {
    const nodes = graph?.nodes || [];
    const edges = graph?.edges || [];
    // 边引用的 START / END 可能不在 nodes 中，补齐占位节点
    const ids = new Set(nodes.map((n: AgentGraphNode) => n.id));
    const data = nodes.map((n: AgentGraphNode) => ({ id: n.id, name: n.label, label: n.label, desc: n.desc }));
    for (const e of edges) {
      for (const id of [e.from, e.to]) {
        if (!ids.has(id)) {
          ids.add(id);
          data.push({ id, name: id, label: id, desc: '' });
        }
      }
    }
    return {
      tooltip: {
        formatter: (
          p: {
            dataType?: string;
            data?: { label?: string; desc?: string; from?: string; to?: string; when?: string };
          },
        ) =>
          p.dataType === 'node'
            ? `${p.data?.label}<br/>${p.data?.desc || ''}`
            : `${p.data?.from} → ${p.data?.to}${p.data?.when ? `（${p.data.when}）` : ''}`,
      },
      series: [
        {
          type: 'graph',
          layout: 'force',
          roam: true,
          draggable: true,
          label: { show: true, position: 'right', fontSize: 12, color: '#1f1f1f' },
          edgeSymbol: ['none', 'arrow'],
          edgeSymbolSize: 8,
          force: { repulsion: 260, edgeLength: 130, gravity: 0.08 },
          lineStyle: { color: '#8c8c8c', width: 1.5, curveness: 0.08 },
          emphasis: { focus: 'adjacency' },
          data,
          links: edges.map((e: AgentGraphEdge) => ({
            source: e.from,
            target: e.to,
            when: e.when,
            label: {
              show: Boolean(e.when),
              formatter: e.when,
              fontSize: 10,
              color: '#8c8c8c',
            },
          })),
        },
      ],
    };
  }, [graph]);

  /** 统一处理 SSE 事件：发起与续跑共用 */
  const applyEvent = useCallback((evt: Record<string, any>) => {
    if (evt.type === 'done') {
      setAnswer(evt.answer || '');
      setUsage({
        runId: evt.runId,
        tokens: evt.tokens,
        quota: evt.quota,
        durationMs: evt.durationMs,
      });
      setTimeline((prev) => [...prev, { type: 'done', text: '协作完成', ts: Date.now() }]);
    } else if (evt.type === 'error') {
      message.error(evt.message || evt.text || '协作任务失败');
      setTimeline((prev) => [...prev, normalizeEvent(evt)]);
    } else if (evt.type === 'hitl_pending') {
      // 图已挂起：展示人工确认面板，确认后走 resume 接口续跑
      setHitl({ threadId: evt.threadId, payload: evt.payload });
      setTimeline((prev) => [
        ...prev,
        {
          type: 'hitl_pending',
          agent: '人工闸门',
          text: evt.payload?.summary || '结论未经评审通过，等待人工确认',
          ts: Date.now(),
        },
      ]);
    } else {
      setTimeline((prev) => [...prev, normalizeEvent(evt)]);
    }
  }, []);

  /** 发起协作 */
  const handleStart = async () => {
    if (running) return;
    if (!task.trim()) {
      message.warning('请输入任务内容');
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setRunning(true);
    setTimeline([]);
    setAnswer('');
    setUsage(null);
    setHitl(null);

    try {
      await agentRunStream({ task: task.trim(), mode }, applyEvent, controller.signal);
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        message.error((err as Error)?.message || '发起协作失败');
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
      loadRuns();
    }
  };

  /** 人工确认后续跑：不重新发起任务，从 interrupt 断点继续 */
  const handleResume = async (action: 'proceed' | 'revise' | 'terminate') => {
    if (!hitl) return;
    const { threadId } = hitl;
    setHitl(null);
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setRunning(true);
    try {
      await agentResumeStream(threadId, { action }, applyEvent, controller.signal);
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        message.error((err as Error)?.message || '续跑失败');
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
      loadRuns();
    }
  };

  /** 停止当前协作 */
  const handleStop = () => {
    abortRef.current?.abort();
  };

  /** 打开历史轨迹抽屉 */
  const openDetail = async (runId: string) => {
    setDrawerRunId(runId);
    setDrawerRun(null);
    setDrawerLoading(true);
    try {
      setDrawerRun(await agentApi.runDetail(runId));
    } catch {
      // 拦截器已提示
    } finally {
      setDrawerLoading(false);
    }
  };

  const runColumns: ColumnsType<any> = [
    { title: 'RunID', dataIndex: 'runId', width: 130, ellipsis: true },
    { title: '任务', dataIndex: 'task', ellipsis: true },
    {
      title: '模式',
      dataIndex: 'mode',
      width: 80,
      render: (v: string) => <Tag color={v === 'deep' ? 'purple' : 'cyan'}>{v}</Tag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (v: string) => <Tag color={statusColor(v)}>{v}</Tag>,
    },
    { title: '发起时间', dataIndex: 'createdAt', width: 170 },
    {
      title: '耗时(ms)',
      dataIndex: 'durationMs',
      width: 100,
      render: (v: number) => v ?? '-',
    },
    { title: '轨迹数', dataIndex: 'traceCount', width: 80 },
    { title: '答案字数', dataIndex: 'answerChars', width: 90 },
    {
      title: '操作',
      width: 120,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => openDetail(r.runId)}>
          查看轨迹
        </Button>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">多 Agent 协作工作台</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            调度 / 检索 / 撰写 / 评审多角色协同，实时回放协作轨迹。
          </Typography.Text>
          <div>
            <Button icon={<SyncOutlined />} onClick={() => { loadGraph(); loadRuns(); }}>
              刷新
            </Button>
          </div>
        </Space>
      </Card>

      <Card size="small" title="使用指南">
        <Space direction="vertical" size={14} style={{ width: '100%' }}>
          <div>
            <Typography.Text strong>四个角色如何协作</Typography.Text>
            <div style={{ marginTop: 8 }}>
              <Space direction="vertical" size={6}>
                {ROLE_GUIDE.map((r) => (
                  <div key={r.name}>
                    <Tag color="blue">{r.name}</Tag>
                    <Typography.Text style={{ fontSize: 13 }}>{r.desc}</Typography.Text>
                  </div>
                ))}
              </Space>
            </div>
          </div>

          <div>
            <Typography.Text strong>怎么操作</Typography.Text>
            <div style={{ marginTop: 8 }}>
              <Typography.Text style={{ fontSize: 13 }}>
                ① 在下方的「发起协作」中输入任务（或直接点示例任务）；
                ② 选择「快速」或「深度」模式；
                ③ 点击「发起协作」，右侧将实时显示调度与角色轨迹；
                ④ 协作完成后答案会展示在轨迹末尾，并在「历史记录」中可回放完整过程。
              </Typography.Text>
            </div>
          </div>

          <div>
            <Typography.Text strong>两种模式的区别</Typography.Text>
            <div style={{ marginTop: 8 }}>
              <Space size={16}>
                <Typography.Text style={{ fontSize: 13 }}>
                  <Tag>快速</Tag>检索范围更小、响应更快，适合简单查询。
                </Typography.Text>
                <Typography.Text style={{ fontSize: 13 }}>
                  <Tag color="geekblue">深度</Tag>更大检索范围并启用精排，适合复杂分析（默认）。
                </Typography.Text>
              </Space>
            </div>
          </div>

          <div>
            <Typography.Text strong>示例任务（点击填入）</Typography.Text>
            <div style={{ marginTop: 8 }}>
              <Space wrap size={8}>
                {EXAMPLE_TASKS.map((t) => (
                  <Button
                    key={t}
                    size="small"
                    type="dashed"
                    onClick={() => setTask(t)}
                  >
                    {t}
                  </Button>
                ))}
              </Space>
            </div>
          </div>

          <div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              也可以在左侧「对话」页开启「多 Agent 协作」开关，直接在对话中发起同样的多角色协作，
              轨迹与答案会随会话保存，无需跳转本页。
            </Typography.Text>
          </div>
        </Space>
      </Card>

      <Row gutter={16}>
        <Col xs={24} lg={10}>
          <Card title="工作流拓扑" className="enterprise-card">
            {!graph ? (
              <Empty description="拓扑加载中" />
            ) : (
              <ReactECharts option={graphOption} style={{ height: 420 }} notMerge />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={14}>
          <Card title="发起协作" className="enterprise-card">
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <Input.TextArea
                rows={4}
                value={task}
                onChange={(e) => setTask(e.target.value)}
                placeholder="输入任务，例如：分析某型号电表的黑屏故障并给出排查步骤"
                maxLength={2000}
                showCount
                disabled={running}
              />
              <Space>
                <Select
                  style={{ width: 140 }}
                  value={mode}
                  onChange={(v) => setMode(v)}
                  options={[
                    { value: 'fast', label: '快速模式' },
                    { value: 'deep', label: '深度模式' },
                  ]}
                  disabled={running}
                />
                <Button
                  type="primary"
                  icon={<PlayCircleOutlined />}
                  loading={running}
                  onClick={handleStart}
                >
                  {running ? '协作中…' : '发起协作'}
                </Button>
                <Button
                  danger
                  icon={<StopOutlined />}
                  disabled={!running}
                  onClick={handleStop}
                >
                  停止
                </Button>
              </Space>

              {hitl && (
                <Alert
                  type="warning"
                  showIcon
                  message="需要人工确认：结论未经评审通过"
                  description={
                    <Space direction="vertical" size={8} style={{ width: '100%' }}>
                      <Typography.Text style={{ fontSize: 13 }}>
                        {hitl.payload?.summary ||
                          'AI 已生成草稿，但结论未经评审通过，请确认后再交付。'}
                      </Typography.Text>
                      <Space wrap>
                        <Button type="primary" onClick={() => handleResume('proceed')}>
                          确认定稿
                        </Button>
                        <Button onClick={() => handleResume('revise')}>继续返工</Button>
                        <Button danger onClick={() => handleResume('terminate')}>
                          终止
                        </Button>
                      </Space>
                    </Space>
                  }
                />
              )}

              <Card size="small" type="inner" title="实时轨迹">
                {timeline.length === 0 ? (
                  <Empty description="尚未发起任务" />
                ) : (
                  <div style={{ maxHeight: 260, overflowY: 'auto' }}>
                    {renderTimeline(timeline)}
                  </div>
                )}
              </Card>

              {usage && (
                <Space size={16} wrap>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    RunID：{usage.runId || '-'}
                  </Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    耗时：{usage.durationMs ?? '-'} ms
                  </Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    Token：{usage.tokens?.totalTokens ?? 0}
                  </Typography.Text>
                </Space>
              )}

              {answer && (
                <Card size="small" type="inner" title="协作答案">
                  <Typography.Paragraph
                    style={{
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      marginBottom: 0,
                      maxHeight: 260,
                      overflowY: 'auto',
                    }}
                  >
                    {answer}
                  </Typography.Paragraph>
                </Card>
              )}
            </Space>
          </Card>
        </Col>
      </Row>

      <Card title="历史协作记录" className="enterprise-card">
        <Table
          rowKey="runId"
          size="small"
          columns={runColumns}
          dataSource={runs}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          locale={{ emptyText: <Empty description="暂无历史记录" /> }}
        />
      </Card>

      <Drawer
        title={`协作轨迹：${drawerRunId || ''}`}
        width={560}
        open={Boolean(drawerRunId)}
        onClose={() => setDrawerRunId(null)}
        loading={drawerLoading}
      >
        {drawerRun?.error ? (
          <Empty description="未找到该记录" />
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Card size="small" type="inner" title="任务">
              <Typography.Paragraph style={{ marginBottom: 0 }}>{drawerRun?.task}</Typography.Paragraph>
              <Space size={8} style={{ marginTop: 8 }}>
                <Tag color={drawerRun?.mode === 'deep' ? 'purple' : 'cyan'}>{drawerRun?.mode}</Tag>
                <Tag color={statusColor(drawerRun?.status)}>{drawerRun?.status}</Tag>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {drawerRun?.createdAt}
                </Typography.Text>
              </Space>
            </Card>
            <Card size="small" type="inner" title="执行轨迹">
              {drawerRun?.trace?.length ? (
                renderTimeline(drawerRun.trace)
              ) : (
                <Empty description="暂无轨迹" />
              )}
            </Card>
            {drawerRun?.answer && (
              <Card size="small" type="inner" title="最终答案">
                <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', marginBottom: 0 }}>
                  {drawerRun.answer}
                </Typography.Paragraph>
              </Card>
            )}
          </Space>
        )}
      </Drawer>
    </Space>
  );
}
