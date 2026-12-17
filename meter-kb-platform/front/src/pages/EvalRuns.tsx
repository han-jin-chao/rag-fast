import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Rate,
  Segmented,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  message,
} from 'antd';
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../api';
import type { ChatMode, EvalGroupStat, EvalResultItem, EvalRun } from '../api/types';

const ERROR_TYPES = ['答案正确', '幻觉', '召回错误', '上下文丢失', '回答冗长', '其他'];

/** 0-1 的小数转百分比展示 */
function pct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '-';
  return `${(v * 100).toFixed(1)}%`;
}

/** 评测平台（仅 ADMIN）：发起批量评测、查看指标、分析 Bad Case、人工打分 */
export default function EvalRunsPage() {
  // 批次列表
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [listLoading, setListLoading] = useState(false);
  // 当前批次详情
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<EvalRun | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [onlyFailed, setOnlyFailed] = useState(false);

  // 发起评测弹窗
  const [runModalOpen, setRunModalOpen] = useState(false);
  const [groups, setGroups] = useState<string[]>([]);
  const [runForm] = Form.useForm<{ name: string; mode: ChatMode; k: number; group?: string }>();

  // 人工评测弹窗
  const [scoreTarget, setScoreTarget] = useState<EvalResultItem | null>(null);
  const [scoreForm] = Form.useForm<{ score?: number; errorType?: string; comment?: string }>();

  const loadRuns = useCallback(async () => {
    setListLoading(true);
    try {
      const data = await evalApi.runs({ page, size });
      setRuns(data.records);
      setTotal(data.total);
    } finally {
      setListLoading(false);
    }
  }, [page, size]);

  const loadDetail = useCallback(async (id: number) => {
    setDetailLoading(true);
    try {
      setDetail(await evalApi.runDetail(id));
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  // 选中批次后加载详情；运行中每 3 秒轮询一次
  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      return;
    }
    loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  useEffect(() => {
    if (detail?.status !== 'RUNNING') return;
    const timer = setInterval(() => {
      if (selectedId !== null) loadDetail(selectedId);
    }, 3000);
    return () => clearInterval(timer);
  }, [detail?.status, selectedId, loadDetail]);

  const openRunModal = async () => {
    try {
      setGroups(await evalApi.groups());
    } catch {
      /* 忽略 */
    }
    runForm.setFieldsValue({ name: '', mode: 'deep', k: 5, group: undefined });
    setRunModalOpen(true);
  };

  const handleCreateRun = async () => {
    const values = await runForm.validateFields();
    const created = await evalApi.createRun({
      name: values.name || undefined,
      mode: values.mode,
      k: values.k,
      group: values.group,
    });
    message.success('已发起评测，正在后台执行');
    setRunModalOpen(false);
    setPage(1);
    await loadRuns();
    setSelectedId(created.id);
  };

  const handleDeleteRun = async (id: number) => {
    await evalApi.deleteRun(id);
    message.success('已删除批次');
    if (selectedId === id) setSelectedId(null);
    loadRuns();
  };

  // 打开人工评测弹窗
  const openScore = (record: EvalResultItem) => {
    setScoreTarget(record);
    scoreForm.setFieldsValue({
      score: record.manualScore ?? undefined,
      errorType: record.manualErrorType ?? undefined,
      comment: record.manualComment ?? undefined,
    });
  };

  const handleScore = async () => {
    if (!scoreTarget) return;
    const values = await scoreForm.validateFields();
    await evalApi.score(scoreTarget.id, {
      score: values.score,
      errorType: values.errorType,
      comment: values.comment,
    });
    message.success('已保存人工评测');
    setScoreTarget(null);
    if (selectedId !== null) loadDetail(selectedId);
  };

  // 分组统计：按当前批次的逐条结果聚合
  const groupStats = useMemo<Record<string, EvalGroupStat>>(() => {
    const out: Record<string, EvalGroupStat> = {};
    for (const r of detail?.results ?? []) {
      const g = r.groupName || '通用';
      const s = out[g] ?? { total: 0, passed: 0, passRate: null, avgRecall: null, avgHallucination: null };
      s.total += 1;
      if (r.passed) s.passed += 1;
      out[g] = s;
    }
    for (const s of Object.values(out)) {
      s.passRate = s.total ? s.passed / s.total : null;
    }
    return out;
  }, [detail]);

  const displayedResults = useMemo(() => {
    const list = detail?.results ?? [];
    if (!onlyFailed) return list;
    return list.filter((r) => !r.passed);
  }, [detail, onlyFailed]);

  const runColumns: ColumnsType<EvalRun> = [
    { title: '批次', dataIndex: 'name', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (v: EvalRun['status']) => {
        if (v === 'DONE') return <Tag color="green">已完成</Tag>;
        if (v === 'FAILED') return <Tag color="red">失败</Tag>;
        return <Tag color="processing">运行中</Tag>;
      },
    },
    {
      title: '模式',
      dataIndex: 'mode',
      width: 80,
      render: (v: ChatMode) => (v === 'deep' ? '深度' : '快速'),
    },
    { title: '用例数', dataIndex: 'caseCount', width: 80 },
    {
      title: '通过率',
      dataIndex: 'passRate',
      width: 100,
      render: (v: number | null) => pct(v),
    },
    { title: '时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 150,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => setSelectedId(record.id)}>
            查看
          </Button>
          <Popconfirm title="确认删除该批次及其结果？" onConfirm={() => handleDeleteRun(record.id)}>
            <Button size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const resultColumns: ColumnsType<EvalResultItem> = [
    {
      title: '结果',
      width: 90,
      render: (_, r) =>
        r.passed ? <Tag color="green">通过</Tag> : <Tag color="red">未通过</Tag>,
    },
    {
      title: '分组',
      dataIndex: 'groupName',
      width: 100,
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    {
      title: '召回文档',
      dataIndex: 'rankedDocs',
      ellipsis: true,
      width: 200,
      render: (v?: string) => v || '-',
    },
    {
      title: 'Recall@k',
      dataIndex: 'recallAtK',
      width: 90,
      render: (v: number | null) => pct(v),
    },
    {
      title: '引用准确率',
      dataIndex: 'citationAccuracy',
      width: 100,
      render: (v: number | null) => pct(v),
    },
    {
      title: '幻觉率',
      dataIndex: 'hallucinationRate',
      width: 80,
      render: (v: number | null) => (
        <span style={{ color: (v ?? 0) > 0.4 ? '#cf1322' : undefined }}>{pct(v)}</span>
      ),
    },
    {
      title: 'BLEU',
      dataIndex: 'bleu',
      width: 70,
      render: (v: number | null) => (v === null ? '-' : v.toFixed(3)),
    },
    {
      title: '耗时',
      dataIndex: 'latencyMs',
      width: 80,
      render: (v: number | null) => (v === null ? '-' : `${v}ms`),
    },
    {
      title: '人工评分',
      dataIndex: 'manualScore',
      width: 90,
      render: (v: number | null) => (v ? <Rate disabled value={v} /> : '-'),
    },
    {
      title: '操作',
      width: 150,
      fixed: 'right' as const,
      render: (_, r) => (
        <Space>
          <Button size="small" onClick={() => openScore(r)}>
            查看
          </Button>
          <Button size="small" type="primary" onClick={() => openScore(r)}>
            打分
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <>
      <Card
        title="评测批次"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={loadRuns}>
              刷新
            </Button>
            <Button type="primary" icon={<PlayCircleOutlined />} onClick={openRunModal}>
              发起评测
            </Button>
          </Space>
        }
      >
        <Table
          rowKey="id"
          loading={listLoading}
          columns={runColumns}
          dataSource={runs}
          pagination={{
            current: page,
            pageSize: size,
            total,
            showSizeChanger: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, s) => {
              setPage(p);
              setSize(s);
            },
          }}
          onRow={(record) => ({ onClick: () => setSelectedId(record.id), style: { cursor: 'pointer' } })}
          rowClassName={(record) => (record.id === selectedId ? 'eval-run-selected' : '')}
        />
      </Card>

      {/* 批次详情 */}
      <Card
        style={{ marginTop: 16 }}
        title={detail ? `批次详情：${detail.name}` : '批次详情'}
        loading={detailLoading}
        extra={
          detail && (
            <Space>
              {detail.status === 'RUNNING' && <Tag color="processing">评测执行中…</Tag>}
              {detail.status === 'FAILED' && <Tag color="red">执行失败</Tag>}
              <Button size="small" onClick={() => selectedId !== null && loadDetail(selectedId)}>
                刷新
              </Button>
            </Space>
          )
        }
      >
        {!detail ? (
          <Empty description="请选择左侧批次查看详情" />
        ) : (
          <>
            {detail.status === 'FAILED' && (
              <Alert
                type="error"
                showIcon
                style={{ marginBottom: 16 }}
                message="评测执行失败"
                description={detail.errorMsg || '请检查 AI 服务日志'}
              />
            )}
            <Descriptions size="small" column={4} bordered style={{ marginBottom: 16 }}>
              <Descriptions.Item label="状态">
                {detail.status === 'DONE' ? '已完成' : detail.status === 'FAILED' ? '失败' : '运行中'}
              </Descriptions.Item>
              <Descriptions.Item label="检索模式">{detail.mode === 'deep' ? '深度（含重排）' : '快速'}</Descriptions.Item>
              <Descriptions.Item label="k">{detail.k}</Descriptions.Item>
              <Descriptions.Item label="用例数">{detail.caseCount}</Descriptions.Item>
            </Descriptions>

            {/* 核心指标卡片 */}
            <div className="eval-metrics">
              <Statistic title="通过率" value={pct(detail.passRate)} />
              <Statistic title="Recall@k" value={pct(detail.avgRecall)} />
              <Statistic title="Precision@k" value={pct(detail.avgPrecision)} />
              <Statistic title="MRR" value={pct(detail.avgMrr)} />
              <Statistic title="BLEU" value={detail.avgBleu ?? '-'} />
              <Statistic title="ROUGE-L" value={detail.avgRouge ?? '-'} />
              <Statistic title="引用准确率" value={pct(detail.avgCitation)} />
              <Statistic title="幻觉率" value={pct(detail.avgHallucination)} />
            </div>

            {/* 分组统计 */}
            {Object.keys(groupStats).length > 0 && (
              <Table
                style={{ marginTop: 16 }}
                rowKey={(r) => r.group}
                size="small"
                title={() => '分组统计'}
                pagination={false}
                dataSource={Object.entries(groupStats).map(([group, s]) => ({ group, ...s }))}
                columns={[
                  { title: '分组', dataIndex: 'group', width: 120 },
                  { title: '用例数', dataIndex: 'total', width: 90 },
                  { title: '通过数', dataIndex: 'passed', width: 90 },
                  {
                    title: '通过率',
                    dataIndex: 'passRate',
                    width: 140,
                    render: (v: number | null) =>
                      v === null ? '-' : <Progress percent={+(v * 100).toFixed(1)} size="small" />,
                  },
                  {
                    title: '平均 Recall@k',
                    dataIndex: 'avgRecall',
                    width: 120,
                    render: (v: number | null) => pct(v),
                  },
                  {
                    title: '平均幻觉率',
                    dataIndex: 'avgHallucination',
                    width: 120,
                    render: (v: number | null) => pct(v),
                  },
                ]}
              />
            )}

            {/* 逐条结果 / Bad Case */}
            <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong>
                逐条结果（{onlyFailed ? `未通过 ${displayedResults.length} / ` : ''}
                {detail.results?.length ?? 0}）
              </strong>
              <Space>
                <Segmented
                  value={onlyFailed ? 'failed' : 'all'}
                  onChange={(v) => setOnlyFailed(v === 'failed')}
                  options={[
                    { label: '全部', value: 'all' },
                    { label: '仅看未通过', value: 'failed' },
                  ]}
                />
              </Space>
            </div>
            <Table
              rowKey="id"
              size="small"
              style={{ marginTop: 8 }}
              loading={detailLoading}
              columns={resultColumns}
              dataSource={displayedResults}
              scroll={{ x: 1200 }}
              pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
              rowClassName={(r) => (r.passed ? '' : 'eval-row-failed')}
            />
          </>
        )}
      </Card>

      {/* 发起评测弹窗 */}
      <Modal
        title="发起批量评测"
        open={runModalOpen}
        onOk={handleCreateRun}
        onCancel={() => setRunModalOpen(false)}
        okText="开始评测"
        destroyOnClose
      >
        <Form form={runForm} layout="vertical" initialValues={{ mode: 'deep', k: 5 }}>
          <Form.Item name="name" label="批次名称">
            <Input placeholder="留空自动命名" />
          </Form.Item>
          <Form.Item name="mode" label="检索模式">
            <Segmented
              options={[
                { label: '快速', value: 'fast' },
                { label: '深度（重排）', value: 'deep' },
              ]}
            />
          </Form.Item>
          <Form.Item name="k" label="检索指标截止位 k">
            <InputNumber min={1} max={50} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="group" label="按分组筛选（留空为全部启用用例）">
            <Select
              allowClear
              placeholder="全部"
              options={groups.map((g) => ({ label: g, value: g }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 结果详情 + 人工评测弹窗 */}
      <Modal
        title="回答详情与人工评测"
        open={!!scoreTarget}
        onCancel={() => setScoreTarget(null)}
        onOk={handleScore}
        okText="保存人工评测"
        width={720}
        destroyOnClose
      >
        {scoreTarget && (
          <>
            <Alert
              style={{ marginBottom: 12 }}
              type={scoreTarget.passed ? 'success' : 'warning'}
              message={
                scoreTarget.passed
                  ? '自动规则判定：通过'
                  : `自动规则判定：未通过（${scoreTarget.failReason || '未知原因'}）`
              }
              description={
                scoreTarget.errorMsg ? `执行异常：${scoreTarget.errorMsg}` : undefined
              }
            />
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="问题" span={2}>
                {scoreTarget.question}
              </Descriptions.Item>
              <Descriptions.Item label="预期答案" span={2}>
                {scoreTarget.expectedAnswer || '-'}
              </Descriptions.Item>
              <Descriptions.Item label="实际召回" span={2}>
                {scoreTarget.rankedDocs || '-'}
              </Descriptions.Item>
              <Descriptions.Item label="Recall@k">
                {pct(scoreTarget.recallAtK)}
              </Descriptions.Item>
              <Descriptions.Item label="引用准确率 / 幻觉率">
                {pct(scoreTarget.citationAccuracy)} / {pct(scoreTarget.hallucinationRate)}
              </Descriptions.Item>
            </Descriptions>

            <div style={{ marginTop: 12 }}>
              <strong>AI 回答</strong>
              <div className="eval-answer-box">{scoreTarget.answer || '（无）'}</div>
            </div>

            {scoreTarget.unsupported && (
              <div style={{ marginTop: 12 }}>
                <strong style={{ color: '#cf1322' }}>疑似幻觉句子</strong>
                <div className="eval-answer-box eval-answer-warn">
                  {scoreTarget.unsupported.split('\n').map((s, i) => (
                    <div key={i}>· {s}</div>
                  ))}
                </div>
              </div>
            )}

            <Form form={scoreForm} layout="vertical" style={{ marginTop: 16 }}>
              <Form.Item name="score" label="人工评分（1-5）">
                <Rate />
              </Form.Item>
              <Form.Item name="errorType" label="错误类型">
                <Select
                  allowClear
                  placeholder="选择错误类型"
                  options={ERROR_TYPES.map((t) => ({ label: t, value: t }))}
                />
              </Form.Item>
              <Form.Item name="comment" label="备注">
                <Input.TextArea rows={2} />
              </Form.Item>
            </Form>
          </>
        )}
      </Modal>
    </>
  );
}
