import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Drawer,
  Input,
  Select,
  Space,
  Timeline,
  Typography,
  message,
} from 'antd';
import { PlayCircleOutlined, StopOutlined, SyncOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { ColumnsType } from 'antd/es/table';
import { agentApi, agentResumeStream, agentRunStream } from '../../api';
import { DataTable, EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import { formatDateTime, formatDuration } from '../../lib/format';
import { neutral } from '../../theme/tokens';
import styles from './Agents.module.css';

/* ============================ 类型与常量（移动页复用） ============================ */

/** 轨迹事件 */
export interface AgentEvent {
  type: string;
  agent?: string;
  text?: string;
  ts?: number | string;
  when?: string;
}

/** Agent 图节点 */
export interface AgentGraphNode {
  id: string;
  label?: string;
  desc?: string;
}

/** Agent 图边 */
export interface AgentGraphEdge {
  from: string;
  to: string;
  when?: string;
}

/** 工作流拓扑 */
export interface AgentGraph {
  nodes?: AgentGraphNode[];
  edges?: AgentGraphEdge[];
}

/** Agent 运行记录 */
export interface AgentRun {
  runId?: string;
  task?: string;
  mode?: string;
  status?: string;
  createdAt?: string;
  durationMs?: number;
  traceCount?: number;
  answerChars?: number;
}

/** Agent 运行详情 */
export interface AgentRunDetail {
  task?: string;
  mode?: string;
  status?: string;
  createdAt?: string;
  error?: string;
  answer?: string;
  trace?: AgentEvent[];
}

/** SSE 事件（接口层为弱类型，这里收敛出页面用到的字段） */
export interface AgentStreamEvent {
  type?: string;
  agent?: string;
  text?: string;
  ts?: number | string;
  answer?: string;
  runId?: string;
  durationMs?: number;
  tokens?: { totalTokens?: number };
  message?: string;
  threadId?: string;
  payload?: { summary?: string };
}

/** 事件类型 → 中文标签 */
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

/** 事件类型 → 语义色标签（统一走 StatusTag） */
const EVENT_TONES: Record<string, StatusTone> = {
  dispatch: 'info',
  agent_start: 'info',
  agent_end: 'neutral',
  tool: 'warning',
  warn: 'warning',
  error: 'error',
  done: 'success',
  hitl_pending: 'warning',
};

/** 事件类型 → 时间线节点色（全部取自设计令牌 CSS 变量） */
const EVENT_TIMELINE_COLORS: Record<string, string> = {
  dispatch: 'var(--brand-primary)',
  agent_start: 'var(--brand-primary-hover)',
  agent_end: 'var(--brand-primary-active)',
  tool: 'var(--semantic-warning)',
  warn: 'var(--semantic-warning)',
  error: 'var(--semantic-error)',
  done: 'var(--semantic-success)',
  hitl_pending: 'var(--semantic-warning)',
};

/** 角色分工说明（使用指南用） */
export const AGENT_ROLE_GUIDE = [
  { name: '调度 Agent', desc: '解析任务、决定派发给谁、判断是否需要返工' },
  { name: '检索 Agent', desc: '并行检索知识库 + 联网搜索，聚合为带来源的证据包' },
  { name: '撰写 Agent', desc: '只依据证据生成结构化答案（结论 / 依据 / 来源）' },
  { name: '评审 Agent', desc: '对照证据做事实核查，未通过则退回返工（最多 3 次）' },
];

/** 示例任务：点击即可填入输入框 */
export const AGENT_EXAMPLE_TASKS = [
  '分析某型号电表黑屏故障的常见原因，并给出排查步骤',
  '对比国网与南网在电表通信协议上的主要差异',
  '梳理电表检定规程中关于误差限的要求，并列出依据文件',
  '某台区出现批量电表离线，给出排查思路与处理建议',
];

/** 运行状态 → 语义色 */
export function agentStatusTone(status?: string): StatusTone {
  if (status === 'ok' || status === 'DONE') return 'success';
  if (status === 'error' || status === 'FAILED') return 'error';
  return 'warning';
}

/** 协作模式 → 语义色 */
export function agentModeTone(mode?: string): StatusTone {
  return mode === 'deep' ? 'info' : 'neutral';
}

/** 把 SSE 事件规整为统一的轨迹事件结构 */
function normalizeEvent(evt: AgentStreamEvent): AgentEvent {
  return {
    type: evt.type ?? '',
    agent: evt.agent,
    text: evt.text,
    ts: evt.ts ?? Date.now(),
  };
}

/** 渲染一条轨迹时间线（桌面 / 移动共用） */
export function renderAgentTimeline(items: AgentEvent[]) {
  return (
    <Timeline
      items={items.map((it, idx) => ({
        key: idx,
        color: EVENT_TIMELINE_COLORS[it.type] ?? 'var(--neutral-text-tertiary)',
        children: (
          <Space direction="vertical" size={2} className={styles.timelineItem}>
            <Space size={8} wrap>
              <StatusTag tone={EVENT_TONES[it.type] ?? 'neutral'}>
                {EVENT_LABELS[it.type] ?? it.type}
              </StatusTag>
              {it.agent ? <Typography.Text strong>{it.agent}</Typography.Text> : null}
              {it.ts ? (
                <Typography.Text type="secondary" className={styles.timelineTs}>
                  {typeof it.ts === 'number'
                    ? new Date(it.ts).toLocaleTimeString('zh-CN')
                    : String(it.ts)}
                </Typography.Text>
              ) : null}
            </Space>
            {it.text ? <div className={styles.timelineText}>{it.text}</div> : null}
          </Space>
        ),
      }))}
    />
  );
}

/** 工作流拓扑图配置（桌面 / 移动共用） */
export function buildAgentGraphOption(graph: AgentGraph | null): EChartsOption {
  const nodes = graph?.nodes ?? [];
  const edges = graph?.edges ?? [];
  // 边引用的 START / END 可能不在 nodes 中，补齐占位节点
  const ids = new Set(nodes.map((n) => n.id));
  // 节点展示名走 name（label 在 ECharts 中是标签样式对象，不能当字符串用）；desc 仅用于 tooltip
  const data: Array<{ id: string; name: string; desc: string }> = nodes.map((n) => ({
    id: n.id,
    name: n.label ?? n.id,
    desc: n.desc ?? '',
  }));
  for (const e of edges) {
    for (const id of [e.from, e.to]) {
      if (!ids.has(id)) {
        ids.add(id);
        data.push({ id, name: id, desc: '' });
      }
    }
  }

  return {
    tooltip: {
      trigger: 'item',
      formatter: (params: unknown) => {
        const p = params as {
          dataType?: string;
          data?: { name?: string; desc?: string; from?: string; to?: string; when?: string };
        };
        return p.dataType === 'node'
          ? `${p.data?.name ?? ''}<br/>${p.data?.desc ?? ''}`
          : `${p.data?.from ?? ''} → ${p.data?.to ?? ''}${
              p.data?.when ? `（${p.data.when}）` : ''
            }`;
      },
    },
    series: [
      {
        type: 'graph',
        layout: 'force',
        roam: true,
        draggable: true,
        label: { show: true, position: 'right', fontSize: 12, color: neutral.text },
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: 8,
        force: { repulsion: 260, edgeLength: 130, gravity: 0.08 },
        lineStyle: { color: neutral.border, width: 1.5, curveness: 0.08 },
        emphasis: { focus: 'adjacency' },
        data,
        links: edges.map((e) => ({
          source: e.from,
          target: e.to,
          when: e.when,
          label: {
            show: Boolean(e.when),
            formatter: e.when ?? '',
            fontSize: 10,
            color: neutral.textTertiary,
          },
        })),
      },
    ],
  };
}

/* ============================ 页面 ============================ */

/** 多 Agent 协作工作台（桌面）：拓扑图 + 发起协作 + 实时轨迹 + 历史记录 */
export default function AgentsPage() {
  const [graph, setGraph] = useState<AgentGraph | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [task, setTask] = useState('');
  const [mode, setMode] = useState<'fast' | 'deep'>('deep');
  const [running, setRunning] = useState(false);
  const [timeline, setTimeline] = useState<AgentEvent[]>([]);
  const [answer, setAnswer] = useState('');
  const [usage, setUsage] = useState<{
    runId?: string;
    durationMs?: number;
    totalTokens?: number;
  } | null>(null);
  /** 人工闸门：图在 interrupt() 处挂起，等用户确认后续跑 */
  const [hitl, setHitl] = useState<{ threadId: string; payload?: { summary?: string } } | null>(null);

  const [drawerRunId, setDrawerRunId] = useState<string | null>(null);
  const [drawerRun, setDrawerRun] = useState<AgentRunDetail | null>(null);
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
    void loadGraph();
    void loadRuns();
  }, [loadGraph, loadRuns]);

  // 卸载时中断进行中的 SSE，避免内存泄漏
  useEffect(() => () => abortRef.current?.abort(), []);

  const graphOption = useMemo(() => buildAgentGraphOption(graph), [graph]);

  /** 统一处理 SSE 事件：发起与续跑共用 */
  const applyEvent = useCallback((evt: AgentStreamEvent) => {
    if (evt.type === 'done') {
      setAnswer(evt.answer ?? '');
      setUsage({
        runId: evt.runId,
        durationMs: evt.durationMs,
        totalTokens: evt.tokens?.totalTokens,
      });
      setTimeline((prev) => [...prev, { type: 'done', text: '协作完成', ts: Date.now() }]);
    } else if (evt.type === 'error') {
      message.error(evt.message || evt.text || '协作任务失败');
      setTimeline((prev) => [...prev, normalizeEvent(evt)]);
    } else if (evt.type === 'hitl_pending') {
      // 图已挂起：展示人工确认面板，确认后走 resume 接口续跑
      setHitl({ threadId: evt.threadId ?? '', payload: evt.payload });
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
      void loadRuns();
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
      void loadRuns();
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

  const refresh = () => {
    void loadGraph();
    void loadRuns();
  };

  const runColumns: ColumnsType<AgentRun> = [
    { title: 'RunID', dataIndex: 'runId', width: 150, ellipsis: true },
    { title: '任务', dataIndex: 'task', ellipsis: true },
    {
      title: '模式',
      dataIndex: 'mode',
      width: 90,
      render: (v: string) => <StatusTag tone={agentModeTone(v)}>{v}</StatusTag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (v: string) => <StatusTag tone={agentStatusTone(v)}>{v}</StatusTag>,
    },
    {
      title: '发起时间',
      dataIndex: 'createdAt',
      width: 170,
      render: (v: string) => formatDateTime(v),
    },
    {
      title: '耗时',
      dataIndex: 'durationMs',
      width: 100,
      render: (v: number) => formatDuration(v),
    },
    { title: '轨迹数', dataIndex: 'traceCount', width: 90 },
    { title: '答案字数', dataIndex: 'answerChars', width: 100 },
    {
      title: '操作',
      width: 110,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          className={styles.linkBtn}
          onClick={() => openDetail(record.runId ?? '')}
        >
          查看轨迹
        </Button>
      ),
    },
  ];

  return (
    <PageContainer
      title="多 Agent 协作"
      description="调度 / 检索 / 撰写 / 评审多角色协同，实时回放协作轨迹。"
      extra={
        <Button icon={<SyncOutlined />} onClick={refresh}>
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        <SectionCard
          title="使用指南"
          description="四个角色如何协作、怎么操作、两种模式的区别"
        >
          <div className={styles.guideGrid}>
            <div className={styles.guideBlock}>
              <Typography.Text strong>四个角色如何协作</Typography.Text>
              <Space direction="vertical" size={6} className={styles.guideList}>
                {AGENT_ROLE_GUIDE.map((r) => (
                  <div key={r.name} className={styles.guideRow}>
                    <StatusTag tone="info" dot={false}>
                      {r.name}
                    </StatusTag>
                    <Typography.Text className={styles.guideDesc}>{r.desc}</Typography.Text>
                  </div>
                ))}
              </Space>
            </div>

            <div className={styles.guideBlock}>
              <Typography.Text strong>怎么操作</Typography.Text>
              <Typography.Paragraph className={styles.guideDesc}>
                ① 在「发起协作」中输入任务（或直接点示例任务）；② 选择「快速」或「深度」模式；
                ③ 点击「发起协作」，右侧将实时显示调度与角色轨迹；④ 协作完成后答案展示在轨迹末尾，
                并在「历史记录」中可回放完整过程。
              </Typography.Paragraph>
              <Typography.Text strong>两种模式的区别</Typography.Text>
              <Space size={16} wrap className={styles.guideModes}>
                <Typography.Text className={styles.guideDesc}>
                  <StatusTag tone="neutral" dot={false}>
                    快速
                  </StatusTag>{' '}
                  检索范围更小、响应更快，适合简单查询。
                </Typography.Text>
                <Typography.Text className={styles.guideDesc}>
                  <StatusTag tone="info" dot={false}>
                    深度
                  </StatusTag>{' '}
                  更大检索范围并启用精排，适合复杂分析（默认）。
                </Typography.Text>
              </Space>
            </div>
          </div>

          <div className={styles.guideExamples}>
            <Typography.Text strong>示例任务（点击填入）</Typography.Text>
            <Space wrap size={8}>
              {AGENT_EXAMPLE_TASKS.map((t) => (
                <Button key={t} size="small" type="dashed" onClick={() => setTask(t)}>
                  {t}
                </Button>
              ))}
            </Space>
          </div>
        </SectionCard>

        <div className={styles.workspace}>
          <SectionCard title="工作流拓扑" className={styles.chartCard} flush>
            {graph ? (
              <ReactECharts className={styles.graph} option={graphOption} notMerge />
            ) : (
              <div className={styles.chartEmpty}>
                <EmptyState title="拓扑加载中" />
              </div>
            )}
          </SectionCard>

          <SectionCard title="发起协作" className={styles.runCard}>
            <Space direction="vertical" size={12} className={styles.runBody}>
              <Input.TextArea
                rows={4}
                value={task}
                onChange={(e) => setTask(e.target.value)}
                placeholder="输入任务，例如：分析某型号电表的黑屏故障并给出排查步骤"
                maxLength={2000}
                showCount
                disabled={running}
              />
              <Space wrap>
                <Select
                  className={styles.modeSelect}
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
                <Button danger icon={<StopOutlined />} disabled={!running} onClick={handleStop}>
                  停止
                </Button>
              </Space>

              {hitl && (
                <Alert
                  type="warning"
                  showIcon
                  message="需要人工确认：结论未经评审通过"
                  description={
                    <Space direction="vertical" size={8} className={styles.hitlBody}>
                      <Typography.Text className={styles.guideDesc}>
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

              <div className={styles.subBlock}>
                <div className={styles.subTitle}>实时轨迹</div>
                {timeline.length === 0 ? (
                  <EmptyState title="尚未发起任务" />
                ) : (
                  <div className={styles.timelineScroll}>{renderAgentTimeline(timeline)}</div>
                )}
              </div>

              {usage && (
                <Space size={16} wrap className={styles.usageRow}>
                  <Typography.Text type="secondary" className={styles.metaText}>
                    RunID：{usage.runId || '-'}
                  </Typography.Text>
                  <Typography.Text type="secondary" className={styles.metaText}>
                    耗时：{formatDuration(usage.durationMs)}
                  </Typography.Text>
                  <Typography.Text type="secondary" className={styles.metaText}>
                    Token：{usage.totalTokens ?? 0}
                  </Typography.Text>
                </Space>
              )}

              {answer && (
                <div className={styles.subBlock}>
                  <div className={styles.subTitle}>协作答案</div>
                  <div className={styles.answer}>{answer}</div>
                </div>
              )}
            </Space>
          </SectionCard>
        </div>

        <SectionCard
          title="历史协作记录"
          description="最近 20 条协作记录，可回放完整轨迹"
          flush
        >
          <DataTable<AgentRun>
            rowKey="runId"
            columns={runColumns}
            dataSource={runs}
            pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条`, hideOnSinglePage: true }}
          />
        </SectionCard>
      </div>

      <Drawer
        title={`协作轨迹：${drawerRunId ?? ''}`}
        width={560}
        open={Boolean(drawerRunId)}
        onClose={() => setDrawerRunId(null)}
        loading={drawerLoading}
      >
        {drawerRun?.error ? (
          <EmptyState title="未找到该记录" />
        ) : (
          <Space direction="vertical" size={16} className={styles.drawerBody}>
            <div className={styles.subBlock}>
              <div className={styles.subTitle}>任务</div>
              <Typography.Paragraph className={styles.drawerTask}>
                {drawerRun?.task}
              </Typography.Paragraph>
              <Space size={8} wrap>
                <StatusTag tone={agentModeTone(drawerRun?.mode)}>{drawerRun?.mode}</StatusTag>
                <StatusTag tone={agentStatusTone(drawerRun?.status)}>{drawerRun?.status}</StatusTag>
                <Typography.Text type="secondary" className={styles.metaText}>
                  {formatDateTime(drawerRun?.createdAt)}
                </Typography.Text>
              </Space>
            </div>

            <div className={styles.subBlock}>
              <div className={styles.subTitle}>执行轨迹</div>
              {drawerRun?.trace?.length ? (
                renderAgentTimeline(drawerRun.trace)
              ) : (
                <EmptyState title="暂无轨迹" />
              )}
            </div>

            {drawerRun?.answer ? (
              <div className={styles.subBlock}>
                <div className={styles.subTitle}>最终答案</div>
                <div className={styles.answer}>{drawerRun.answer}</div>
              </div>
            ) : null}
          </Space>
        )}
      </Drawer>
    </PageContainer>
  );
}
