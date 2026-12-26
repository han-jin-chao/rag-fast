import { useState } from 'react';
import { Alert, Button, Col, InputNumber, Popconfirm, Progress, Row, Select, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../../api/device';
import type { DeviceChannel, DeviceTestPlan, DeviceTestRun } from '../../../api/device';
import { DataTable, SectionCard, StatusTag } from '../../../components/ui';
import { fmtTime } from './common';
import { runStatusMeta } from './testPlanMeta';
import RunDetailModal from './RunDetailModal';
import styles from './TestPlanTab.module.css';

interface RunPaneProps {
  plans: DeviceTestPlan[];
  channels: DeviceChannel[];
  runs: DeviceTestRun[];
  loading: boolean;
  selectedPlanId?: number;
  runChannelId?: number;
  repeat: number;
  repeatInterval: number;
  running: boolean;
  onSelectPlan: (id: number) => void;
  onChannelChange: (id: number) => void;
  onRepeatChange: (value: number) => void;
  onIntervalChange: (value: number) => void;
  onRun: () => void;
  onReloadRuns: () => void;
  /** 运行完成后引导前往「④ 报文分析」 */
  onNext?: () => void;
}

/** 执行与运行记录面板：执行区 + 运行批次列表 + 批次详情 */
export default function RunPane({
  plans,
  channels,
  runs,
  loading,
  selectedPlanId,
  runChannelId,
  repeat,
  repeatInterval,
  running,
  onSelectPlan,
  onChannelChange,
  onRepeatChange,
  onIntervalChange,
  onRun,
  onReloadRuns,
  onNext,
}: RunPaneProps) {
  const [viewRun, setViewRun] = useState<DeviceTestRun | null>(null);

  /** 最近一次批次：已完成 / 失败时给出「下一步」引导 */
  const latestRun = runs[0];
  const latestFinishedRun =
    latestRun && (latestRun.status === 'DONE' || latestRun.status === 'FAILED') ? latestRun : null;

  const handleStop = async (id: number) => {
    await deviceApi.stopRun(id);
    message.success('已发送停止指令');
    onReloadRuns();
  };

  const handleResume = async (id: number) => {
    try {
      await deviceApi.resumeRun(id);
      message.success('已从断点继续执行');
    } catch {
      message.error('续跑失败：该批次可能已完成或方案已变更');
    }
    onReloadRuns();
  };

  const runColumns: ColumnsType<DeviceTestRun> = [
    {
      title: '批次号',
      dataIndex: 'id',
      width: 100,
      render: (v: number) => `#${v}`,
    },
    {
      title: '方案',
      key: 'plan',
      ellipsis: true,
      render: (_, r) => r.planName ?? (r.planId ? `#${r.planId}` : '—'),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: DeviceTestRun['status']) => {
        const meta = runStatusMeta(v);
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    {
      title: '进度',
      key: 'progress',
      width: 220,
      render: (_, r) => {
        const pct = r.total ? Math.round((r.passed / r.total) * 100) : 0;
        return (
          <Space size={8} className={styles.progressCell}>
            <span className={styles.hintText}>
              {r.passed}/{r.total}
            </span>
            <Progress
              percent={pct}
              size="small"
              className={styles.progressBar}
              status={r.failed > 0 ? 'exception' : undefined}
            />
          </Space>
        );
      },
    },
    {
      title: '失败数',
      dataIndex: 'failed',
      width: 90,
      render: (v: number) =>
        v > 0 ? <StatusTag tone="error">{v}</StatusTag> : <span className={styles.hintText}>0</span>,
    },
    {
      title: '开始时间',
      key: 'started',
      width: 180,
      render: (_, r) => fmtTime(r.startedAt ?? r.createTime),
    },
    {
      title: '操作',
      key: 'actions',
      width: 150,
      render: (_, r) => (
        <Space size={0} wrap>
          <Button type="link" size="small" onClick={() => setViewRun(r)}>
            查看步骤
          </Button>
          {r.status === 'RUNNING' ? (
            <Popconfirm title="确定停止该批次？" onConfirm={() => handleStop(r.id)}>
              <Button type="link" size="small" danger>
                停止
              </Button>
            </Popconfirm>
          ) : null}
          {r.status === 'STOPPED' || r.status === 'FAILED' ? (
            <Button type="link" size="small" onClick={() => handleResume(r.id)}>
              续跑
            </Button>
          ) : null}
        </Space>
      ),
    },
  ];

  const mobileActions = (r: DeviceTestRun) => (
    <Space size={4} wrap>
      <Button size="small" onClick={() => setViewRun(r)}>
        查看步骤
      </Button>
      {r.status === 'RUNNING' ? (
        <Popconfirm title="确定停止该批次？" onConfirm={() => handleStop(r.id)}>
          <Button size="small" danger>
            停止
          </Button>
        </Popconfirm>
      ) : null}
      {r.status === 'STOPPED' || r.status === 'FAILED' ? (
        <Button size="small" onClick={() => handleResume(r.id)}>
          续跑
        </Button>
      ) : null}
    </Space>
  );

  return (
    <Space direction="vertical" size={16} className={styles.fullWidth}>
      <SectionCard
        title="执行区"
        description="默认 重复 1 次、间隔 0 ms"
      >
        <Row gutter={[16, 12]}>
          <Col xs={24} md={14}>
            <div className={styles.fieldLabel}>选择方案</div>
            <Select
              className={styles.control}
              value={selectedPlanId}
              onChange={onSelectPlan}
              placeholder="选择要执行的测试方案"
              options={plans.map((p) => ({ value: p.id, label: p.name }))}
            />
          </Col>
          <Col xs={24} md={10}>
            <div className={styles.fieldLabel}>选择通道</div>
            <Select
              className={styles.control}
              value={runChannelId}
              onChange={onChannelChange}
              placeholder="选择执行通道"
              options={channels.map((c) => ({ value: c.id, label: `${c.name}（${c.port}）` }))}
            />
          </Col>
          <Col xs={12} md={5}>
            <div className={styles.fieldLabel}>重复次数</div>
            <InputNumber
              className={styles.control}
              min={1}
              max={100}
              value={repeat}
              onChange={(v) => onRepeatChange(v ?? 1)}
            />
          </Col>
          <Col xs={12} md={6}>
            <div className={styles.fieldLabel}>重复间隔（ms）</div>
            <InputNumber
              className={styles.control}
              min={0}
              value={repeatInterval}
              onChange={(v) => onIntervalChange(v ?? 0)}
            />
          </Col>
          <Col xs={24} md={13} className={styles.runActionCol}>
            <Button type="primary" loading={running} onClick={onRun} disabled={!selectedPlanId}>
              执行
            </Button>
          </Col>
        </Row>
      </SectionCard>

      {onNext && latestFinishedRun ? (
        <Alert
          type="success"
          showIcon
          message={
            <Space size={4} wrap>
              <span>运行完成（批次 #{latestFinishedRun.id}），下一步：</span>
              <Button type="link" size="small" className={styles.inlineLink} onClick={onNext}>
                分析报文 →
              </Button>
            </Space>
          }
        />
      ) : null}

      <SectionCard title="运行记录" flush>
        <DataTable<DeviceTestRun>
          rowKey="id"
          size="small"
          loading={loading}
          columns={runColumns}
          dataSource={runs}
          pagination={{ pageSize: 8, showTotal: (t) => `共 ${t} 条` }}
          emptyText="暂无运行记录"
          mobileActions={mobileActions}
        />
      </SectionCard>

      <RunDetailModal run={viewRun} onClose={() => setViewRun(null)} />
    </Space>
  );
}
