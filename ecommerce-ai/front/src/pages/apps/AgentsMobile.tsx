import { Button, Collapse, Drawer, Input, Segmented, Space, Timeline } from 'antd';
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { AgentRun } from '../../api/types';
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
import { useAgentController } from './AgentsPage';
import styles from './AgentsMobile.module.css';

const MODES = [
  { label: '快速', value: 'fast' },
  { label: '深度', value: 'deep' },
];

function runTone(status: AgentRun['status']): StatusTone {
  if (status === 'SUCCESS') return 'success';
  if (status === 'FAILED') return 'error';
  if (status === 'RUNNING') return 'info';
  return 'neutral';
}

/** Agent 协作（移动端）：卡片化纵向堆叠，运行详情走底部抽屉 */
export default function AgentsMobile() {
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

  const columns = [
    { title: 'Run ID', dataIndex: 'runId', key: 'runId' },
    { title: '任务', dataIndex: 'task', key: 'task' },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (s: AgentRun['status']) => <StatusTag tone={runTone(s)}>{s || '-'}</StatusTag>,
    },
    { title: '模式', dataIndex: 'mode', key: 'mode' },
    { title: '创建时间', dataIndex: 'createTime', key: 'createTime' },
  ];

  return (
    <PageContainer title="Agent 协作" description="关系编排、任务协作与历史运行" className={styles.page}>
      <ChartCard
        title="Agent 关系图"
        minHeight={240}
        toolbar={
          <Button size="small" icon={<ReloadOutlined />} onClick={agent.loadGraph}>
            刷新
          </Button>
        }
      >
        {agent.graph.nodes.length ? (
          <ReactECharts option={graphOption} notMerge style={{ height: 240 }} />
        ) : (
          <div className={styles.chartEmpty}>
            <EmptyState title="暂无 Agent 图数据" />
          </div>
        )}
      </ChartCard>

      <SectionCard title="发起协作" className={styles.section}>
        <Space className={styles.modeRow}>
          <span>模式</span>
          <Segmented
            size="small"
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
            block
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

      <SectionCard title="历史运行" className={styles.section}>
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
        placement="bottom"
        height="80%"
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
