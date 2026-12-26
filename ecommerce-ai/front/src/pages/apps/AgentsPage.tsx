import { useCallback, useEffect, useState } from 'react';
import { Button, Collapse, Drawer, Input, Segmented, Space, Timeline, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { agentApi, streamAgent } from '../../api';
import type { AgentGraph, AgentRun, AgentRunEvent, TraceEvent } from '../../api/types';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import TraceList from './components/TraceList';
import styles from './AgentsPage.module.css';

const MODES = [
  { label: '快速', value: 'fast' },
  { label: '深度', value: 'deep' },
];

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

function runTone(status: AgentRun['status']): StatusTone {
  if (status === 'SUCCESS') return 'success';
  if (status === 'FAILED') return 'error';
  if (status === 'RUNNING') return 'info';
  return 'neutral';
}

const runColumns: ColumnsType<AgentRun> = [
  { title: 'Run ID', dataIndex: 'runId', key: 'runId', ellipsis: true },
  { title: '任务', dataIndex: 'task', key: 'task', ellipsis: true },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: AgentRun['status']) => <StatusTag tone={runTone(s)}>{s || '-'}</StatusTag>,
  },
  { title: '模式', dataIndex: 'mode', key: 'mode' },
  { title: '创建时间', dataIndex: 'createTime', key: 'createTime' },
];

/**
 * Agent 协作控制器：关系图 + 任务协作（SSE 流式）+ 历史运行分页 + 运行详情。
 * 桌面与移动端共用，SSE 语义与原页面一致。
 */
export function useAgentController() {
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

  const loadGraph = useCallback(async () => {
    try {
      setGraph(await agentApi.graph());
    } catch {
      // 拦截器已提示
    }
  }, []);

  const loadRuns = useCallback(async (p = 1) => {
    try {
      const data = await agentApi.runs({ page: p, size: 10 });
      setRuns(data.records);
      setTotal(data.total);
    } catch {
      // 拦截器已提示
    }
  }, []);

  useEffect(() => {
    void loadGraph();
    void loadRuns(1);
  }, [loadGraph, loadRuns]);

  const start = useCallback(async () => {
    if (!task.trim() || running) return;
    setRunning(true);
    setAnswer('');
    setTraces([]);
    try {
      await streamAgent(
        { task: task.trim(), mode },
        {
          onToken: (t) => setAnswer((prev) => prev + t),
          onTool: (name, content) => setTraces((prev) => [...prev, { type: 'tool', name, content }]),
          onEvent: (p) =>
            setTraces((prev) => [...prev, { type: 'event', content: JSON.stringify(p) }]),
          onDone: (a) => setAnswer(a || '（无返回内容）'),
          onError: (m) => message.error(m),
        }
      );
      void loadRuns(1);
      setPage(1);
    } catch {
      // 已提示
    } finally {
      setRunning(false);
    }
  }, [task, running, mode, loadRuns]);

  const openDetail = useCallback(async (run: AgentRun) => {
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
  }, []);

  const closeDetail = useCallback(() => setDrawerOpen(false), []);

  const changePage = useCallback(
    (p: number) => {
      setPage(p);
      void loadRuns(p);
    },
    [loadRuns]
  );

  return {
    graph,
    task,
    setTask,
    mode,
    setMode,
    running,
    answer,
    traces,
    runs,
    total,
    page,
    detail,
    detailEvents,
    drawerOpen,
    loadGraph,
    start,
    openDetail,
    closeDetail,
    changePage,
  };
}

/** Agent 协作（桌面）：关系图 + 任务协作 + 历史运行 */
export default function AgentsPage() {
  const agent = useAgentController();

  const graphOption: EChartsOption = {
    tooltip: { trigger: 'item' },
    series: [
      {
        type: 'graph',
        layout: 'force',
        roam: true,
        label: { show: true },
        force: { repulsion: 220, edgeLength: 120 },
        data: agent.graph.nodes.map((n) => ({ id: n.id, name: n.label, value: n.desc ?? '' })),
        links: agent.graph.edges.map((e) => ({
          source: e.from,
          target: e.to,
          label: { show: !!e.when, formatter: e.when ?? '' },
        })),
        lineStyle: { curveness: 0.12 },
      },
    ],
  };

  const columns: ColumnsType<AgentRun> = [
    ...runColumns,
    {
      title: '操作',
      key: 'action',
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => agent.openDetail(r)}>
          详情
        </Button>
      ),
    },
  ];

  return (
    <PageContainer title="Agent 协作" description="多 Agent 关系编排、任务协作与历史运行">
      <div className={styles.topGrid}>
        <ChartCard
          title="Agent 关系图"
          minHeight={320}
          toolbar={
            <Button size="small" icon={<ReloadOutlined />} onClick={agent.loadGraph}>
              刷新
            </Button>
          }
        >
          {agent.graph.nodes.length ? (
            <ReactECharts option={graphOption} notMerge style={{ height: 320 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无 Agent 图数据" />
            </div>
          )}
        </ChartCard>

        <SectionCard title="发起协作">
          <Space className={styles.modeRow}>
            <span>模式</span>
            <Segmented
              value={agent.mode}
              options={MODES}
              onChange={(v) => agent.setMode(v as 'fast' | 'deep')}
            />
          </Space>
          <Input.TextArea
            value={agent.task}
            onChange={(e) => agent.setTask(e.target.value)}
            placeholder="输入任务目标，例如：查询 XX 型号的现货与报价，并生成销售话术"
            autoSize={{ minRows: 3, maxRows: 6 }}
          />
          <div className={styles.actions}>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              loading={agent.running}
              disabled={!agent.task.trim()}
              onClick={agent.start}
            >
              发起协作
            </Button>
          </div>

          {agent.answer || agent.traces.length ? (
            <div className={styles.result}>
              <div className={styles.resultTitle}>协作结果</div>
              <div className={styles.markdown}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{agent.answer}</ReactMarkdown>
              </div>
              {agent.traces.length ? (
                <Collapse
                  className={styles.traceCollapse}
                  size="small"
                  items={[
                    {
                      key: 't',
                      label: `工具 / 事件（${agent.traces.length}）`,
                      children: <TraceList traces={agent.traces} />,
                    },
                  ]}
                />
              ) : null}
            </div>
          ) : null}
        </SectionCard>
      </div>

      <SectionCard title="历史运行" className={styles.runsCard}>
        <DataTable<AgentRun>
          rowKey="runId"
          dataSource={agent.runs}
          columns={columns}
          onRowClick={agent.openDetail}
          renderMobileCard={(r) => (
            <div>
              <div className={styles.runTitle}>{r.task || r.runId}</div>
              <div className={styles.runMeta}>
                <StatusTag tone={runTone(r.status)}>{r.status || '-'}</StatusTag>
                <span className={styles.runMode}>{r.mode || '-'}</span>
              </div>
              <div className={styles.runId}>{r.runId}</div>
            </div>
          )}
          mobileActions={(r) => (
            <Button type="link" size="small" onClick={() => agent.openDetail(r)}>
              详情
            </Button>
          )}
          pagination={{
            current: agent.page,
            pageSize: 10,
            total: agent.total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: agent.changePage,
          }}
        />
      </SectionCard>

      <Drawer
        title={`运行详情 ${agent.detail?.runId ?? ''}`}
        width={560}
        open={agent.drawerOpen}
        onClose={agent.closeDetail}
      >
        <Space direction="vertical" className={styles.drawerBody}>
          <div className={styles.drawerHead}>
            <StatusTag tone={runTone(agent.detail?.status)}>{agent.detail?.status || '-'}</StatusTag>
            <span>{agent.detail?.task}</span>
          </div>
          {agent.detail?.answer ? (
            <div className={styles.drawerAnswer}>
              <div className={styles.resultTitle}>答案</div>
              <div className={styles.markdown}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{agent.detail.answer}</ReactMarkdown>
              </div>
            </div>
          ) : null}
          <div>
            <div className={styles.timelineTitle}>事件时间线</div>
            {agent.detailEvents.length ? (
              <Timeline
                items={agent.detailEvents.map((e, i) => ({
                  key: i,
                  color: e.type === 'tool' ? 'blue' : 'gray',
                  children: (
                    <div>
                      <Space size={6}>
                        <StatusTag tone="neutral">{e.type || 'event'}</StatusTag>
                        {e.agent ? <StatusTag tone="info">{e.agent}</StatusTag> : null}
                        {e.name ? <b>{e.name}</b> : null}
                      </Space>
                      <pre className={styles.timelinePre}>
                        {e.content || JSON.stringify(e.data ?? {})}
                      </pre>
                    </div>
                  ),
                }))}
              />
            ) : (
              <EmptyState title="暂无事件轨迹" />
            )}
          </div>
        </Space>
      </Drawer>
    </PageContainer>
  );
}
