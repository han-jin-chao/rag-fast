import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Collapse,
  Drawer,
  Input,
  Pagination,
  Select,
  Space,
  Typography,
  message,
} from 'antd';
import { PlayCircleOutlined, StopOutlined, SyncOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import { agentApi, agentResumeStream, agentRunStream } from '../../api';
import { EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { formatDateTime, formatDuration } from '../../lib/format';
import {
  AGENT_EXAMPLE_TASKS,
  AGENT_ROLE_GUIDE,
  agentModeTone,
  agentStatusTone,
  buildAgentGraphOption,
  renderAgentTimeline,
} from './AgentsPage';
import type { AgentEvent, AgentGraph, AgentRun, AgentRunDetail, AgentStreamEvent } from './AgentsPage';
import styles from './Agents.module.css';

/** 多 Agent 协作（移动）：单列卡片流 + 触控 ≥44px + 无横向滚动 */
export default function AgentsMobile() {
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
  const [hitl, setHitl] = useState<{ threadId: string; payload?: { summary?: string } } | null>(null);

  const [page, setPage] = useState(1);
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

  useEffect(() => () => abortRef.current?.abort(), []);

  const graphOption = useMemo(() => buildAgentGraphOption(graph), [graph]);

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
      setTimeline((prev) => [...prev, { type: 'error', text: evt.text ?? evt.message, ts: Date.now() }]);
    } else if (evt.type === 'hitl_pending') {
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
      setTimeline((prev) => [
        ...prev,
        { type: evt.type ?? '', agent: evt.agent, text: evt.text, ts: evt.ts ?? Date.now() },
      ]);
    }
  }, []);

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

  const handleStop = () => {
    abortRef.current?.abort();
  };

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

  const pageSize = 10;
  const total = runs.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const currentPage = Math.min(page, totalPages);
  const pageRuns = runs.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <PageContainer
      title="多 Agent 协作"
      description="调度 / 检索 / 撰写 / 评审多角色协同，实时回放协作轨迹"
      extra={
        <Button icon={<SyncOutlined />} onClick={refresh}>
          刷新
        </Button>
      }
    >
      <div className={styles.mobilePage}>
        <SectionCard title="发起协作" description="输入任务，实时回放多角色协作轨迹">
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

            <Select
              className={styles.mobileMode}
              value={mode}
              onChange={(v) => setMode(v)}
              options={[
                { value: 'fast', label: '快速模式' },
                { value: 'deep', label: '深度模式' },
              ]}
              disabled={running}
            />

            <div className={styles.mobileActions}>
              <Button
                type="primary"
                block
                className={styles.touchBtn}
                icon={<PlayCircleOutlined />}
                loading={running}
                onClick={handleStart}
              >
                {running ? '协作中…' : '发起协作'}
              </Button>
              <Button
                block
                danger
                className={styles.touchBtn}
                icon={<StopOutlined />}
                disabled={!running}
                onClick={handleStop}
              >
                停止
              </Button>
            </div>

            <Space wrap size={8}>
              {AGENT_EXAMPLE_TASKS.slice(0, 2).map((t) => (
                <Button key={t} size="small" type="dashed" onClick={() => setTask(t)}>
                  {t}
                </Button>
              ))}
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
                    <div className={styles.mobileActions}>
                      <Button
                        type="primary"
                        block
                        className={styles.touchBtn}
                        onClick={() => handleResume('proceed')}
                      >
                        确认定稿
                      </Button>
                      <Button
                        block
                        className={styles.touchBtn}
                        onClick={() => handleResume('revise')}
                      >
                        继续返工
                      </Button>
                      <Button
                        block
                        danger
                        className={styles.touchBtn}
                        onClick={() => handleResume('terminate')}
                      >
                        终止
                      </Button>
                    </div>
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

        <SectionCard title="历史协作记录" description={`最近 ${total} 条`}>
          {total === 0 ? (
            <EmptyState title="暂无历史记录" description="发起一次协作后，记录会出现在这里" />
          ) : (
            <>
              <div className={styles.runList}>
                {pageRuns.map((r, idx) => (
                  <div className={styles.runItem} key={r.runId ?? idx}>
                    <div className={styles.runItemHeader}>
                      <Typography.Text strong ellipsis className={styles.runId}>
                        {r.runId || '-'}
                      </Typography.Text>
                      <StatusTag tone={agentStatusTone(r.status)}>{r.status || '-'}</StatusTag>
                    </div>
                    <div className={styles.runTask}>{r.task || '-'}</div>
                    <div className={styles.runMeta}>
                      <StatusTag tone={agentModeTone(r.mode)} dot={false}>
                        {r.mode || '-'}
                      </StatusTag>
                      <span>{formatDateTime(r.createdAt)}</span>
                      <span>耗时 {formatDuration(r.durationMs)}</span>
                      <span>轨迹 {r.traceCount ?? 0}</span>
                    </div>
                    <Button
                      block
                      className={styles.touchBtn}
                      onClick={() => openDetail(r.runId ?? '')}
                    >
                      查看轨迹
                    </Button>
                  </div>
                ))}
              </div>
              {total > pageSize && (
                <div className={styles.mobilePager}>
                  <Pagination
                    current={currentPage}
                    pageSize={pageSize}
                    total={total}
                    showTotal={(t) => `共 ${t} 条`}
                    onChange={(p) => setPage(p)}
                  />
                </div>
              )}
            </>
          )}
        </SectionCard>

        <SectionCard title="工作流拓扑" flush>
          {graph ? (
            <ReactECharts className={styles.mobileGraph} option={graphOption} notMerge />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="拓扑加载中" />
            </div>
          )}
        </SectionCard>

        <SectionCard title="使用指南" description="四个角色如何协作、两种模式的区别">
          <Collapse
            className={styles.guideCollapse}
            items={[
              {
                key: 'roles',
                label: '四个角色如何协作',
                children: (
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
                ),
              },
              {
                key: 'modes',
                label: '两种模式的区别',
                children: (
                  <Space direction="vertical" size={8}>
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
                ),
              },
            ]}
          />
        </SectionCard>
      </div>

      <Drawer
        title={`协作轨迹：${drawerRunId ?? ''}`}
        width="100%"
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
