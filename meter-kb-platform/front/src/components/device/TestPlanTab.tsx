import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  message,
} from 'antd';
import {
  CloudUploadOutlined,
  DeleteOutlined,
  EditOutlined,
  PlayCircleOutlined,
  RobotOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../api/device';
import { saasApi } from '../../api/saas';
import type {
  DeviceChannel,
  DeviceProtocol,
  DeviceStep,
  DeviceStepResult,
  DeviceTestPlan,
  DeviceTestRun,
} from '../../api/device';
import { HEX_FONT_FAMILY, fieldLabelStyle, fmtTime, unwrapData } from './common';

const RUN_STATUS_META: Record<DeviceTestRun['status'], { color: string; label: string }> = {
  RUNNING: { color: 'processing', label: '运行中' },
  DONE: { color: 'success', label: '已完成' },
  FAILED: { color: 'error', label: '失败' },
  STOPPED: { color: 'default', label: '已停止' },
};

/** Tab4：测试方案与执行 */
export default function TestPlanTab({ onNext }: { onNext?: () => void } = {}) {
  const [plans, setPlans] = useState<DeviceTestPlan[]>([]);
  const [runs, setRuns] = useState<DeviceTestRun[]>([]);
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [channels, setChannels] = useState<DeviceChannel[]>([]);
  const [loading, setLoading] = useState(false);

  // 子页签：测试方案 / 执行与运行记录
  const [activeKey, setActiveKey] = useState('plan');

  // 执行区
  const [selectedPlanId, setSelectedPlanId] = useState<number | undefined>(undefined);
  const [runChannelId, setRunChannelId] = useState<number | undefined>(undefined);
  const [repeat, setRepeat] = useState(1);
  const [repeatInterval, setRepeatInterval] = useState(0);
  const [running, setRunning] = useState(false);

  // 方案表单
  const [planModal, setPlanModal] = useState<{ open: boolean; mode: 'ai' | 'edit'; id?: number }>({
    open: false,
    mode: 'edit',
  });
  const [planName, setPlanName] = useState('');
  const [planProtocolId, setPlanProtocolId] = useState<number | undefined>(undefined);
  const [planChannelId, setPlanChannelId] = useState<number | undefined>(undefined);
  const [stepsText, setStepsText] = useState('');
  const [planAdvice, setPlanAdvice] = useState('');
  const [planSaving, setPlanSaving] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);

  // 运行详情
  const [runView, setRunView] = useState<{ open: boolean; id?: number }>({ open: false });
  const [runDetail, setRunDetail] = useState<DeviceTestRun | null>(null);
  const [runSteps, setRunSteps] = useState<DeviceStepResult[]>([]);
  const [runViewLoading, setRunViewLoading] = useState(false);
  const [pushing, setPushing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [ps, rs, protos, chs] = await Promise.all([
        deviceApi.plans(),
        deviceApi.runs(undefined, 20),
        deviceApi.protocols(),
        deviceApi.channels(),
      ]);
      setPlans(ps);
      setRuns(rs);
      setProtocols(protos);
      setChannels(chs);
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const protoName = (id?: number) =>
    id === undefined ? '—' : protocols.find((p) => p.id === id)?.name ?? `#${id}`;
  const channelName = (id?: number) =>
    id === undefined ? '—' : channels.find((c) => c.id === id)?.name ?? `#${id}`;

  // 存在运行中批次时，每 1.5 秒刷新运行记录
  const hasRunning = runs.some((r) => r.status === 'RUNNING');
  useEffect(() => {
    if (!hasRunning) return;
    const timer = setInterval(() => {
      deviceApi
        .runs(undefined, 20)
        .then(setRuns)
        .catch(() => undefined);
    }, 1500);
    return () => clearInterval(timer);
  }, [hasRunning]);

  // 运行详情弹窗打开且批次运行中时，每 1.5 秒刷新 run 与步骤
  const runViewId = runView.id;
  const runDetailStatus = runDetail?.status;
  useEffect(() => {
    if (!runView.open || runViewId == null || runDetailStatus !== 'RUNNING') return;
    const timer = setInterval(() => {
      Promise.all([deviceApi.run(runViewId), deviceApi.runSteps(runViewId)])
        .then(([r, steps]) => {
          setRunDetail(r);
          setRunSteps(steps);
        })
        .catch(() => undefined);
    }, 1500);
    return () => clearInterval(timer);
  }, [runView.open, runViewId, runDetailStatus]);

  /** 最近一次批次：已完成 / 失败时给出「下一步」引导 */
  const latestRun = runs[0];
  const latestFinishedRun =
    latestRun && (latestRun.status === 'DONE' || latestRun.status === 'FAILED') ? latestRun : null;

  /** 编辑方案 */
  const openEditPlan = (record: DeviceTestPlan) => {
    setPlanModal({ open: true, mode: 'edit', id: record.id });
    setPlanName(record.name);
    setPlanProtocolId(record.protocolId);
    setPlanChannelId(record.channelId);
    setPlanAdvice('');
    try {
      setStepsText(JSON.stringify(JSON.parse(record.steps || '[]'), null, 2));
    } catch {
      setStepsText(record.steps || '');
    }
  };

  /** AI 生成方案 */
  const openAiPlan = (record?: DeviceTestPlan) => {
    setPlanModal({ open: true, mode: 'ai' });
    setPlanName('');
    setPlanProtocolId(record?.protocolId);
    setPlanChannelId(undefined);
    setStepsText('');
    setPlanAdvice('');
  };

  const handleSuggest = async () => {
    if (!planProtocolId) {
      message.warning('请选择协议');
      return;
    }
    setAiLoading(true);
    try {
      const res = await unwrapData<{ name: string; steps: DeviceStep[]; advice: string }>(
        deviceApi.suggestPlan(planProtocolId),
      );
      setPlanName(res.name);
      setStepsText(JSON.stringify(res.steps, null, 2));
      setPlanAdvice(res.advice);
    } catch {
      /* 提示已统一 */
    } finally {
      setAiLoading(false);
    }
  };

  const savePlan = async () => {
    if (!planName.trim()) {
      message.warning('请填写方案名称');
      return;
    }
    let steps: DeviceStep[];
    try {
      steps = JSON.parse(stepsText || '[]') as DeviceStep[];
    } catch {
      message.error('steps JSON 格式错误，请检查后重试');
      return;
    }
    setPlanSaving(true);
    try {
      await deviceApi.savePlan(
        {
          name: planName.trim(),
          protocolId: planProtocolId,
          channelId: planChannelId,
          steps: JSON.stringify(steps),
        },
        planModal.id,
      );
      message.success('方案已保存');
      setPlanModal((s) => ({ ...s, open: false }));
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setPlanSaving(false);
    }
  };

  const handleDeletePlan = async (id: number) => {
    await deviceApi.deletePlan(id);
    message.success('方案已删除');
    load();
  };

  const handleSelectPlan = (id: number) => {
    setSelectedPlanId(id);
    setRunChannelId(plans.find((p) => p.id === id)?.channelId ?? undefined);
  };

  /** 执行方案 */
  const handleRun = async () => {
    if (!selectedPlanId) {
      message.warning('请选择方案');
      return;
    }
    if (!runChannelId) {
      message.warning('请选择通道');
      return;
    }
    setRunning(true);
    try {
      const run = await deviceApi.runPlan(selectedPlanId, {
        channelId: runChannelId,
        repeat,
        repeatIntervalMs: repeatInterval,
      });
      message.success(`已创建运行批次 #${run.id}`);
      const rs = await deviceApi.runs(undefined, 20);
      setRuns(rs.some((r) => r.id === run.id) ? rs : [run, ...rs]);
    } catch {
      /* 提示已统一 */
    } finally {
      setRunning(false);
    }
  };

  /** 查看步骤 */
  const openRunView = async (record: DeviceTestRun) => {
    setRunView({ open: true, id: record.id });
    setRunDetail(record);
    setRunSteps([]);
    setRunViewLoading(true);
    try {
      setRunSteps(await deviceApi.runSteps(record.id));
    } catch {
      /* 提示已统一 */
    } finally {
      setRunViewLoading(false);
    }
  };

  /** 把当前批次的测试报告推送到全部已启用的 SaaS 渠道 */
  const handlePushReport = async () => {
    if (!runDetail) return;
    setPushing(true);
    try {
      const res = await saasApi.pushDeviceReport(runDetail.id);
      if (res.targetCount === 0) {
        message.warning('尚未接入任何启用的 SaaS 渠道，请先在「SaaS 集成」中接入');
      } else if (res.successCount === res.targetCount) {
        message.success(`测试报告已推送至 ${res.successCount} 个渠道`);
      } else {
        message.warning(`报告推送完成：成功 ${res.successCount} / ${res.targetCount}`);
      }
    } catch {
      /* 提示已统一 */
    } finally {
      setPushing(false);
    }
  };

  const handleStop = async (id: number) => {
    await deviceApi.stopRun(id);
    message.success('已发送停止指令');
    const rs = await deviceApi.runs(undefined, 20);
    setRuns(rs);
    if (runView.id === id) {
      deviceApi.run(id).then(setRunDetail).catch(() => undefined);
    }
  };

  const planColumns: ColumnsType<DeviceTestPlan> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '协议',
      key: 'protocol',
      width: 150,
      ellipsis: true,
      render: (_, r) => protoName(r.protocolId),
    },
    {
      title: '通道',
      key: 'channel',
      width: 150,
      ellipsis: true,
      render: (_, r) => channelName(r.channelId),
    },
    { title: '步骤数', dataIndex: 'stepCount', width: 90, render: (v: number) => v ?? 0 },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      width: 170,
      render: (v?: string) => fmtTime(v),
    },
    {
      title: '操作',
      key: 'actions',
      width: 130,
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title={r.protocolId ? 'AI 生成方案' : '该方案未关联协议，无法 AI 生成'}>
            <span>
              <Button
                type="text"
                size="small"
                icon={<RobotOutlined />}
                disabled={!r.protocolId}
                aria-label="AI 生成方案"
                onClick={() => openAiPlan(r)}
              />
            </span>
          </Tooltip>
          <Tooltip title="编辑方案">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="编辑方案"
              onClick={() => openEditPlan(r)}
            />
          </Tooltip>
          <Tooltip title="选中并前往执行">
            <Button
              type="text"
              size="small"
              icon={<PlayCircleOutlined />}
              aria-label="执行方案"
              onClick={() => {
                setSelectedPlanId(r.id);
                setRunChannelId(r.channelId);
                setActiveKey('run');
                message.info(`已在执行区选中方案「${r.name}」`);
              }}
            />
          </Tooltip>
          <Popconfirm title="确定删除该方案？" onConfirm={() => handleDeletePlan(r.id)}>
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              aria-label="删除方案"
            />
          </Popconfirm>
        </Space>
      ),
    },
  ];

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
      width: 100,
      render: (v: DeviceTestRun['status']) => {
        const meta = RUN_STATUS_META[v] ?? { color: 'default', label: v };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '进度',
      key: 'progress',
      width: 220,
      render: (_, r) => {
        const pct = r.total ? Math.round((r.passed / r.total) * 100) : 0;
        return (
          <Space size={8}>
            <span style={{ fontSize: 12, color: '#8c8c8c' }}>
              {r.passed}/{r.total}
            </span>
            <Progress
              percent={pct}
              size="small"
              style={{ width: 120, margin: 0 }}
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
        v > 0 ? <Tag color="red">{v}</Tag> : <span style={{ color: '#8c8c8c' }}>0</span>,
    },
    {
      title: '开始时间',
      key: 'started',
      width: 170,
      render: (_, r) => fmtTime(r.startedAt ?? r.createTime),
    },
    {
      title: '操作',
      key: 'actions',
      width: 150,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openRunView(r)}>
            查看步骤
          </Button>
          {r.status === 'RUNNING' ? (
            <Popconfirm title="确定停止该批次？" onConfirm={() => handleStop(r.id)}>
              <Button type="link" size="small" danger>
                停止
              </Button>
            </Popconfirm>
          ) : null}
        </Space>
      ),
    },
  ];

  const stepColumns: ColumnsType<DeviceStepResult> = [
    {
      title: '步骤',
      key: 'step',
      width: 170,
      render: (_, r) => `#${r.stepIndex + 1} ${r.stepName}`,
    },
    {
      title: '请求 hex',
      dataIndex: 'requestHex',
      width: 190,
      ellipsis: true,
      render: (v?: string) => (
        <span style={{ fontFamily: HEX_FONT_FAMILY, fontSize: 12 }}>{v || '—'}</span>
      ),
    },
    {
      title: '响应 hex',
      dataIndex: 'responseHex',
      width: 190,
      ellipsis: true,
      render: (v?: string) => (
        <span style={{ fontFamily: HEX_FONT_FAMILY, fontSize: 12 }}>{v || '—'}</span>
      ),
    },
    {
      title: '耗时',
      dataIndex: 'latencyMs',
      width: 90,
      render: (v?: number) => (v === undefined ? '—' : `${v} ms`),
    },
    {
      title: '结果',
      dataIndex: 'passed',
      width: 90,
      render: (v?: number) =>
        v === 1 ? <Tag color="success">通过</Tag> : v === 0 ? <Tag color="error">失败</Tag> : '—',
    },
    {
      title: '消息',
      dataIndex: 'message',
      render: (v?: string) => v || '—',
    },
  ];

  return (
    <Card style={{ borderRadius: 8 }}>
      <Tabs
        activeKey={activeKey}
        onChange={setActiveKey}
        items={[
          {
            key: 'plan',
            label: '测试方案',
            children: (
              <div>
                {plans.length > 0 ? (
                  <div style={{ marginBottom: 12, textAlign: 'right' }}>
                    <Button icon={<RobotOutlined />} onClick={() => openAiPlan()}>
                      AI 生成方案
                    </Button>
                  </div>
                ) : null}
                {plans.length === 0 && !loading ? (
                  <div style={{ padding: '32px 0 40px', textAlign: 'center' }}>
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={
                        <Space direction="vertical" size={8}>
                          <span style={{ color: 'rgba(0, 0, 0, 0.88)', fontWeight: 500 }}>
                            暂无测试方案
                          </span>
                          <span
                            style={{ fontSize: 12, color: '#8c8c8c', lineHeight: 1.8 }}
                          >
                            测试方案 = 一组按顺序执行的报文步骤。
                            <br />
                            可以先 AI 生成，再手动微调。
                          </span>
                        </Space>
                      }
                    />
                    <Button
                      type="primary"
                      size="large"
                      icon={<RobotOutlined />}
                      onClick={() => openAiPlan()}
                    >
                      AI 生成测试方案
                    </Button>
                  </div>
                ) : (
                  <Table<DeviceTestPlan>
                    rowKey="id"
                    size="small"
                    loading={loading}
                    columns={planColumns}
                    dataSource={plans}
                    pagination={{ pageSize: 6, showTotal: (t) => `共 ${t} 条` }}
                    locale={{
                      emptyText: (
                        <Empty
                          image={Empty.PRESENTED_IMAGE_SIMPLE}
                          description="暂无测试方案"
                        />
                      ),
                    }}
                  />
                )}
              </div>
            ),
          },
          {
            key: 'run',
            label: '执行与运行记录',
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Card
                  size="small"
                  title="执行区"
                  extra={
                    <span style={{ fontSize: 12, color: 'rgba(0, 0, 0, 0.45)' }}>
                      默认 重复 1 次、间隔 0 ms
                    </span>
                  }
                >
                  <Row gutter={[16, 12]}>
                    <Col span={24} md={14}>
                      <div style={fieldLabelStyle}>选择方案</div>
                      <Select
                        style={{ width: '100%' }}
                        value={selectedPlanId}
                        onChange={handleSelectPlan}
                        placeholder="选择要执行的测试方案"
                        options={plans.map((p) => ({ value: p.id, label: p.name }))}
                      />
                    </Col>
                    <Col span={24} md={10}>
                      <div style={fieldLabelStyle}>选择通道</div>
                      <Select
                        style={{ width: '100%' }}
                        value={runChannelId}
                        onChange={setRunChannelId}
                        placeholder="选择执行通道"
                        options={channels.map((c) => ({
                          value: c.id,
                          label: `${c.name}（${c.port}）`,
                        }))}
                      />
                    </Col>
                    <Col span={12} md={5}>
                      <div style={fieldLabelStyle}>重复次数</div>
                      <InputNumber
                        style={{ width: '100%' }}
                        min={1}
                        max={100}
                        value={repeat}
                        onChange={(v) => setRepeat(v ?? 1)}
                      />
                    </Col>
                    <Col span={12} md={6}>
                      <div style={fieldLabelStyle}>重复间隔（ms）</div>
                      <InputNumber
                        style={{ width: '100%' }}
                        min={0}
                        value={repeatInterval}
                        onChange={(v) => setRepeatInterval(v ?? 0)}
                      />
                    </Col>
                    <Col span={24} md={13} style={{ display: 'flex', justifyContent: 'flex-end' }}>
                      <Button
                        type="primary"
                        loading={running}
                        onClick={handleRun}
                        disabled={!selectedPlanId}
                      >
                        执行
                      </Button>
                    </Col>
                  </Row>
                </Card>

                {onNext && latestFinishedRun ? (
                  <Alert
                    type="success"
                    showIcon
                    message={
                      <Space size={4} wrap>
                        <span>
                          运行完成（批次 #{latestFinishedRun.id}），下一步：
                        </span>
                        <Button
                          type="link"
                          size="small"
                          style={{ padding: 0, height: 'auto' }}
                          onClick={onNext}
                        >
                          分析报文 →
                        </Button>
                      </Space>
                    }
                  />
                ) : null}

                <Card size="small" title="运行记录">
                  <Table<DeviceTestRun>
                    rowKey="id"
                    size="small"
                    loading={loading}
                    columns={runColumns}
                    dataSource={runs}
                    pagination={{ pageSize: 8, showTotal: (t) => `共 ${t} 条` }}
                    locale={{
                      emptyText: (
                        <Empty
                          image={Empty.PRESENTED_IMAGE_SIMPLE}
                          description="暂无运行记录"
                        />
                      ),
                    }}
                  />
                </Card>
              </Space>
            ),
          },
        ]}
      />

      {/* 方案新增 / 编辑 / AI 生成 */}
      <Modal
        open={planModal.open}
        title={
          planModal.mode === 'ai'
            ? 'AI 生成测试方案'
            : planModal.id
              ? '编辑测试方案'
              : '新增测试方案'
        }
        width={720}
        onCancel={() => setPlanModal((s) => ({ ...s, open: false }))}
        onOk={savePlan}
        okText="保存方案"
        confirmLoading={planSaving}
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          {planModal.mode === 'ai' ? (
            <div>
              <div style={fieldLabelStyle}>选择协议</div>
              <Space style={{ width: '100%' }}>
                <Select
                  style={{ flex: 1 }}
                  value={planProtocolId}
                  onChange={setPlanProtocolId}
                  placeholder="选择协议"
                  showSearch
                  optionFilterProp="label"
                  options={protocols.map((p) => ({ value: p.id, label: p.name }))}
                />
                <Button
                  type="primary"
                  icon={<RobotOutlined />}
                  loading={aiLoading}
                  onClick={handleSuggest}
                >
                  AI 生成
                </Button>
              </Space>
            </div>
          ) : (
            <div>
              <div style={fieldLabelStyle}>关联协议</div>
              <Select
                style={{ width: '100%' }}
                allowClear
                value={planProtocolId}
                onChange={setPlanProtocolId}
                placeholder="选择协议"
                options={protocols.map((p) => ({ value: p.id, label: p.name }))}
              />
            </div>
          )}

          <div>
            <div style={fieldLabelStyle}>方案名称</div>
            <Input
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              placeholder="例如：电表参数读取回归"
            />
          </div>
          <div>
            <div style={fieldLabelStyle}>绑定通道（可选）</div>
            <Select
              style={{ width: '100%' }}
              allowClear
              value={planChannelId}
              onChange={setPlanChannelId}
              placeholder="默认使用方案绑定的通道"
              options={channels.map((c) => ({ value: c.id, label: `${c.name}（${c.port}）` }))}
            />
          </div>
          {planAdvice ? (
            <Alert type="info" showIcon message="AI 建议" description={planAdvice} />
          ) : null}
          <div>
            <div style={fieldLabelStyle}>步骤（steps JSON）</div>
            <Input.TextArea
              rows={10}
              value={stepsText}
              onChange={(e) => setStepsText(e.target.value)}
              style={{ fontFamily: HEX_FONT_FAMILY, fontSize: 12 }}
              placeholder='[{"name":"读取参数","params":{"addr":1},"waitMs":200,"retry":2}]'
            />
          </div>
        </Space>
      </Modal>

      {/* 运行批次步骤详情 */}
      <Modal
        open={runView.open}
        title={runDetail ? `运行批次 #${runDetail.id} · ${runDetail.planName ?? ''}` : '运行批次'}
        width={960}
        footer={
          runDetail ? (
            <Space>
              <Button
                icon={<CloudUploadOutlined />}
                loading={pushing}
                onClick={handlePushReport}
              >
                推送报告到 SaaS
              </Button>
              <Button onClick={() => setRunView({ open: false })}>关闭</Button>
            </Space>
          ) : null
        }
        onCancel={() => setRunView({ open: false })}
      >
        {runDetail ? (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Alert
              type="info"
              showIcon
              message="测试报告可一键投递到飞书 / 企业微信 / 钉钉等已启用渠道，便于项目协同与客户汇报。"
            />
            <Descriptions column={4} size="small" bordered>
              <Descriptions.Item label="状态">
                {(() => {
                  const meta = RUN_STATUS_META[runDetail.status] ?? {
                    color: 'default',
                    label: runDetail.status,
                  };
                  return <Tag color={meta.color}>{meta.label}</Tag>;
                })()}
              </Descriptions.Item>
              <Descriptions.Item label="进度">
                {runDetail.passed}/{runDetail.total}
              </Descriptions.Item>
              <Descriptions.Item label="失败数">{runDetail.failed}</Descriptions.Item>
              <Descriptions.Item label="开始">{fmtTime(runDetail.startedAt)}</Descriptions.Item>
              <Descriptions.Item label="结束" span={2}>
                {fmtTime(runDetail.endedAt)}
              </Descriptions.Item>
              <Descriptions.Item label="错误信息" span={2}>
                {runDetail.errorMsg || '—'}
              </Descriptions.Item>
            </Descriptions>
            <Table<DeviceStepResult>
              rowKey="id"
              size="small"
              loading={runViewLoading}
              columns={stepColumns}
              dataSource={runSteps}
              pagination={false}
              locale={{ emptyText: '暂无步骤结果' }}
            />
          </Space>
        ) : null}
      </Modal>
    </Card>
  );
}