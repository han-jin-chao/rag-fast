import { useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Segmented,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tabs,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DashboardOutlined, PlusOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { evalApi } from '../api';
import { getRunMetrics, listRuns as listEvalRuns } from '../api/evalViz';
import type { EvalRunBrief, RunMetrics, RunMetricsCase } from '../api/evalViz';
import type { EvalCase, EvalPlan, EvalRun, EvalTrace } from '../api/types';

interface CaseForm {
  id?: number;
  groupName: string;
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: boolean;
}

interface RunForm {
  name: string;
  mode: string;
  k?: number;
}

interface PlanForm {
  id?: number;
  name: string;
  groupName?: string;
}

/** 评测中心（ADMIN）：用例集 / 方案与执行 / 质量仪表盘 / 轨迹复盘 */
export default function EvalCenter() {
  const [tab, setTab] = useState('cases');
  const [groups, setGroups] = useState<string[]>([]);
  const [groupName, setGroupName] = useState('');

  // 用例
  const [cases, setCases] = useState<EvalCase[]>([]);
  const [caseTotal, setCaseTotal] = useState(0);
  const [casePage, setCasePage] = useState(1);
  const [caseLoading, setCaseLoading] = useState(false);
  const [caseModal, setCaseModal] = useState(false);
  const [caseSubmitting, setCaseSubmitting] = useState(false);
  const [editingCase, setEditingCase] = useState<EvalCase | null>(null);
  const [caseForm] = Form.useForm<CaseForm>();

  // 方案与执行
  const [plans, setPlans] = useState<EvalPlan[]>([]);
  const [planModal, setPlanModal] = useState(false);
  const [planSubmitting, setPlanSubmitting] = useState(false);
  const [editingPlan, setEditingPlan] = useState<EvalPlan | null>(null);
  const [planForm] = Form.useForm<PlanForm>();
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [runTotal, setRunTotal] = useState(0);
  const [runPage, setRunPage] = useState(1);
  const [runLoading, setRunLoading] = useState(false);
  const [runModal, setRunModal] = useState(false);
  const [runSubmitting, setRunSubmitting] = useState(false);
  const [runForm] = Form.useForm<RunForm>();

  // 仪表盘
  const [quickQuestion, setQuickQuestion] = useState('');
  const [quicking, setQuicking] = useState(false);
  const [quickResult, setQuickResult] = useState<unknown>(null);

  // 轨迹
  const [traces, setTraces] = useState<EvalTrace[]>([]);
  const [traceTotal, setTraceTotal] = useState(0);
  const [tracePage, setTracePage] = useState(1);
  const [traceLoading, setTraceLoading] = useState(false);
  const [scoreModal, setScoreModal] = useState(false);
  const [scoreValue, setScoreValue] = useState<number>(60);
  const [scoring, setScoring] = useState<EvalTrace | null>(null);

  // 指标看板（图表可视化）
  const [vizRuns, setVizRuns] = useState<EvalRunBrief[]>([]);
  const [vizRunId, setVizRunId] = useState<string | undefined>(undefined);
  const [vizData, setVizData] = useState<RunMetrics | null>(null);
  const [vizLoading, setVizLoading] = useState(false);

  const loadGroups = async () => {
    try {
      setGroups(await evalApi.groups());
    } catch {
      // 拦截器已提示
    }
  };

  const loadCases = async (p = 1) => {
    setCaseLoading(true);
    try {
      const data = await evalApi.cases({ page: p, size: 10, groupName: groupName || undefined });
      setCases(data.records);
      setCaseTotal(data.total);
      setCasePage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setCaseLoading(false);
    }
  };

  const loadPlans = async () => {
    try {
      const data = await evalApi.plans();
      setPlans(data ?? []);
    } catch {
      // 拦截器已提示
    }
  };

  const loadRuns = async (p = 1) => {
    setRunLoading(true);
    try {
      const data = await evalApi.runs({ page: p, size: 10 });
      setRuns(data.records);
      setRunTotal(data.total);
      setRunPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRunLoading(false);
    }
  };

  const loadTraces = async (p = 1) => {
    setTraceLoading(true);
    try {
      const data = await evalApi.traces({ page: p, size: 10 });
      setTraces(data.records);
      setTraceTotal(data.total);
      setTracePage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setTraceLoading(false);
    }
  };

  /** 拉取单次评测的图表指标（AI 服务） */
  const loadViz = async (runId: string) => {
    setVizLoading(true);
    try {
      setVizData(await getRunMetrics(runId));
    } catch {
      setVizData(null);
    } finally {
      setVizLoading(false);
    }
  };

  /** 拉取评测历史，默认选中最近一次 */
  const loadVizRuns = async () => {
    try {
      const rs = await listEvalRuns();
      setVizRuns(rs || []);
      if (rs && rs.length > 0) {
        setVizRunId((cur) => cur ?? rs[0].runId);
      }
    } catch {
      setVizRuns([]);
    }
  };

  useEffect(() => {
    loadGroups();
  }, []);

  useEffect(() => {
    if (tab === 'cases') loadCases(1);
    if (tab === 'runs') {
      loadPlans();
      loadRuns(1);
    }
    if (tab === 'dashboard') {
      loadCases(1);
      loadRuns(1);
    }
    if (tab === 'traces') loadTraces(1);
    if (tab === 'viz') loadVizRuns();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, groupName]);

  // 选中 run 变化时拉取指标
  useEffect(() => {
    if (vizRunId) loadViz(vizRunId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vizRunId]);

  const submitCase = async () => {
    const values = await caseForm.validateFields();
    setCaseSubmitting(true);
    try {
      if (editingCase?.id) {
        await evalApi.updateCase(editingCase.id, { ...values, enabled: values.enabled ? 1 : 0 });
        message.success('用例已更新');
      } else {
        await evalApi.createCase({ ...values, enabled: values.enabled ? 1 : 0 });
        message.success('用例已创建');
      }
      setCaseModal(false);
      loadCases(casePage);
    } catch {
      // 校验或请求失败
    } finally {
      setCaseSubmitting(false);
    }
  };

  const toggleCase = async (r: EvalCase, enabled: boolean) => {
    await evalApi.updateCase(r.id, { enabled: enabled ? 1 : 0 });
    loadCases(casePage);
  };

  const removeCase = async (r: EvalCase) => {
    await evalApi.deleteCase(r.id);
    message.success('已删除');
    loadCases(casePage);
  };

  const submitPlan = async () => {
    const values = await planForm.validateFields();
    setPlanSubmitting(true);
    try {
      if (editingPlan?.id) {
        await evalApi.updatePlan(editingPlan.id, values as unknown as Partial<EvalPlan>);
        message.success('方案已更新');
      } else {
        await evalApi.createPlan(values as unknown as Partial<EvalPlan>);
        message.success('方案已创建');
      }
      setPlanModal(false);
      loadPlans();
    } catch {
      // 校验或请求失败
    } finally {
      setPlanSubmitting(false);
    }
  };

  const submitRun = async () => {
    const values = await runForm.validateFields();
    setRunSubmitting(true);
    try {
      await evalApi.createRun(values as unknown as Record<string, unknown>);
      message.success('评测批次已创建');
      setRunModal(false);
      loadRuns(1);
    } catch {
      // 校验或请求失败
    } finally {
      setRunSubmitting(false);
    }
  };

  const removeRun = async (r: EvalRun) => {
    await evalApi.deleteRun(r.id);
    message.success('已删除');
    loadRuns(runPage);
  };

  const quickEval = async () => {
    if (!quickQuestion.trim()) return;
    setQuicking(true);
    try {
      setQuickResult(await evalApi.quick({ question: quickQuestion.trim() }));
    } catch {
      // 拦截器已提示
    } finally {
      setQuicking(false);
    }
  };

  const submitScore = async () => {
    if (!scoring) return;
    await evalApi.score(scoring.id, { score: scoreValue });
    message.success('评分已保存');
    setScoreModal(false);
    loadTraces(tracePage);
  };

  const promote = async (r: EvalTrace) => {
    // TODO: 后端 promote 入参字段未明确，这里按 traceId 提交，联调时按实际契约调整
    await evalApi.promote({ traceId: r.id });
    message.success('已沉淀为用例');
  };

  const caseColumns: ColumnsType<EvalCase> = [
    { title: '分组', dataIndex: 'groupName', key: 'groupName', width: 140 },
    { title: '问题', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: '期望答案', dataIndex: 'expectedAnswer', key: 'expectedAnswer', ellipsis: true },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 80,
      render: (v: number, r) => (
        <Switch size="small" checked={!!v} onChange={(c) => toggleCase(r, c)} />
      ),
    },
    { title: '创建时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 130,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setEditingCase(r);
              caseForm.setFieldsValue({ ...r, enabled: !!r.enabled });
              setCaseModal(true);
            }}
          >
            编辑
          </Button>
          <Popconfirm title="删除该用例？" onConfirm={() => removeCase(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const planColumns: ColumnsType<EvalPlan> = [
    { title: '方案名', dataIndex: 'name', key: 'name', ellipsis: true },
    { title: '分组', dataIndex: 'groupName', key: 'groupName', width: 160 },
    { title: '用例数', dataIndex: 'caseCount', key: 'caseCount', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <Tag>{s || '-'}</Tag>,
    },
    { title: '创建时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 130,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setEditingPlan(r);
              planForm.setFieldsValue({ ...r });
              setPlanModal(true);
            }}
          >
            编辑
          </Button>
          <Popconfirm
            title="删除该方案？"
            onConfirm={async () => {
              await evalApi.deletePlan(r.id);
              loadPlans();
            }}
          >
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const runColumns: ColumnsType<EvalRun> = [
    { title: '批次', dataIndex: 'name', key: 'name', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (s: EvalRun['status']) => (
        <Tag color={s === 'SUCCESS' ? 'green' : s === 'FAILED' ? 'red' : 'blue'}>{s}</Tag>
      ),
    },
    { title: '用例数', dataIndex: 'caseCount', key: 'caseCount', width: 90 },
    { title: '通过', dataIndex: 'passCount', key: 'passCount', width: 80 },
    {
      title: '通过率',
      dataIndex: 'passRate',
      key: 'passRate',
      width: 140,
      render: (v: number | null) =>
        v == null ? '-' : <Progress percent={Math.round(v)} size="small" />,
    },
    { title: '平均召回', dataIndex: 'avgRecall', key: 'avgRecall', width: 100 },
    { title: '创建时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 90,
      render: (_, r) => (
        <Popconfirm title="删除该批次？" onConfirm={() => removeRun(r)}>
          <Button type="link" size="small" danger>
            删除
          </Button>
        </Popconfirm>
      ),
    },
  ];

  const traceColumns: ColumnsType<EvalTrace> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    { title: 'Run', dataIndex: 'runId', key: 'runId', width: 90 },
    { title: '问题', dataIndex: 'question', key: 'question', ellipsis: true },
    {
      title: '评分',
      dataIndex: 'score',
      key: 'score',
      width: 90,
      render: (v: number | null) => (v == null ? <Tag>未评</Tag> : <Tag color="green">{v}</Tag>),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <Tag>{s || '-'}</Tag>,
    },
    { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setScoring(r);
              setScoreValue(r.score ?? 60);
              setScoreModal(true);
            }}
          >
            评分
          </Button>
          <Popconfirm title="沉淀为评测用例？" onConfirm={() => promote(r)}>
            <Button type="link" size="small">
              沉淀
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const avgPassRate = runs.length
    ? Math.round(runs.reduce((s, r) => s + (r.passRate ?? 0), 0) / runs.length)
    : 0;

  const dashboardOption = {
    tooltip: { trigger: 'axis' as const },
    grid: { left: 48, right: 24, top: 32, bottom: 40 },
    xAxis: { type: 'category' as const, data: runs.map((r) => r.name) },
    yAxis: { type: 'value' as const, max: 100, name: '通过率 %' },
    series: [
      {
        type: 'bar' as const,
        data: runs.map((r) => r.passRate ?? 0),
        itemStyle: { color: '#1677ff', borderRadius: [6, 6, 0, 0] },
        label: { show: true, position: 'top' as const },
      },
    ],
  } as EChartsOption;

  // ---- 指标看板图表配置 ----

  /** 指标雷达图：Recall@K / Hit@K / MRR / Precision@K / ROUGE-L / 通过率（归一化 0~1） */
  const vizRadarOption = useMemo(() => {
    const avg = vizData?.summary?.avg || {};
    const raw: { name: string; value: number | null }[] = [
      { name: 'Recall@K', value: avg.recallAtK ?? null },
      { name: 'Hit@K', value: avg.hitAtK ?? null },
      { name: 'MRR', value: avg.mrr ?? null },
      { name: 'Precision@K', value: avg.precisionAtK ?? null },
      { name: 'ROUGE-L', value: avg.rougeL ?? null },
      { name: '通过率', value: vizData?.summary?.passRate ?? null },
    ];
    const clamp = (v: number | null) => (v == null ? 0 : Math.max(0, Math.min(1, Number(v))));
    return {
      tooltip: {},
      radar: {
        indicator: raw.map((r) => ({ name: r.name, max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar' as const,
          areaStyle: {},
          data: [{ value: raw.map((r) => clamp(r.value)), name: '指标' }],
        },
      ],
    };
  }, [vizData]);

  /** 分组柱状图：各分组 passRate / avgRecall */
  const vizGroupOption = useMemo(() => {
    const groups = vizData?.groups || [];
    return {
      tooltip: { trigger: 'axis' as const },
      legend: { data: ['通过率', '平均召回'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: { type: 'category' as const, data: groups.map((g) => g.group) },
      yAxis: { type: 'value' as const, min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'bar' as const,
          barMaxWidth: 32,
          itemStyle: { color: '#1677ff', borderRadius: [4, 4, 0, 0] },
          data: groups.map((g) => g.passRate ?? 0),
        },
        {
          name: '平均召回',
          type: 'bar' as const,
          barMaxWidth: 32,
          itemStyle: { color: '#52c41a', borderRadius: [4, 4, 0, 0] },
          data: groups.map((g) => g.avgRecall ?? 0),
        },
      ],
    };
  }, [vizData]);

  /** 趋势折线图：最近 10 次 run 的 passRate / Recall@K / MRR */
  const vizTrendOption = useMemo(() => {
    const trend = vizData?.trend || [];
    return {
      tooltip: { trigger: 'axis' as const },
      legend: { data: ['通过率', 'Recall@K', 'MRR'], top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category' as const,
        boundaryGap: false,
        data: trend.map((t) => String(t.createdAt || '').slice(5, 16)),
      },
      yAxis: { type: 'value' as const, min: 0, max: 1 },
      series: [
        {
          name: '通过率',
          type: 'line' as const,
          smooth: true,
          connectNulls: true,
          itemStyle: { color: '#1677ff' },
          data: trend.map((t) => t.passRate),
        },
        {
          name: 'Recall@K',
          type: 'line' as const,
          smooth: true,
          connectNulls: true,
          itemStyle: { color: '#52c41a' },
          data: trend.map((t) => t.recallAtK),
        },
        {
          name: 'MRR',
          type: 'line' as const,
          smooth: true,
          connectNulls: true,
          itemStyle: { color: '#fa8c16' },
          data: trend.map((t) => t.mrr),
        },
      ],
    };
  }, [vizData]);

  /** 逐用例指标表（可排序） */
  const vizColumns: ColumnsType<RunMetricsCase> = useMemo(
    () => [
      {
        title: '用例ID',
        dataIndex: 'id',
        width: 100,
        sorter: (a, b) => String(a.id).localeCompare(String(b.id)),
      },
      {
        title: '分组',
        dataIndex: 'group',
        width: 110,
        sorter: (a, b) => String(a.group).localeCompare(String(b.group)),
      },
      {
        title: 'Recall@K',
        dataIndex: 'recallAtK',
        width: 100,
        sorter: (a, b) => (a.recallAtK ?? -1) - (b.recallAtK ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: 'Hit@K',
        dataIndex: 'hitAtK',
        width: 90,
        sorter: (a, b) => (a.hitAtK ?? -1) - (b.hitAtK ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: 'MRR',
        dataIndex: 'mrr',
        width: 90,
        sorter: (a, b) => (a.mrr ?? -1) - (b.mrr ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: 'Precision@K',
        dataIndex: 'precisionAtK',
        width: 110,
        sorter: (a, b) => (a.precisionAtK ?? -1) - (b.precisionAtK ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: 'ROUGE-L',
        dataIndex: 'rougeL',
        width: 100,
        sorter: (a, b) => (a.rougeL ?? -1) - (b.rougeL ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: 'BLEU',
        dataIndex: 'bleu',
        width: 90,
        sorter: (a, b) => (a.bleu ?? -1) - (b.bleu ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: '通过',
        dataIndex: 'passed',
        width: 90,
        sorter: (a, b) => Number(a.passed) - Number(b.passed),
        render: (v: boolean) => <Tag color={v ? 'success' : 'error'}>{v ? '通过' : '未通过'}</Tag>,
      },
    ],
    [],
  );

  const tabItems = [
    {
      key: 'cases',
      label: '用例集',
      children: (
        <Card className="enterprise-card">
          <Space style={{ marginBottom: 12 }} wrap>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                setEditingCase(null);
                caseForm.resetFields();
                caseForm.setFieldsValue({ enabled: true, groupName: groupName || undefined });
                setCaseModal(true);
              }}
            >
              新建用例
            </Button>
            <Select
              value={groupName}
              onChange={(v) => setGroupName(v)}
              options={[{ label: '全部分组', value: '' }, ...groups.map((g) => ({ label: g, value: g }))]}
              style={{ width: 180 }}
            />
          </Space>
          <Table<EvalCase>
            rowKey="id"
            loading={caseLoading}
            dataSource={cases}
            columns={caseColumns}
            pagination={{
              current: casePage,
              pageSize: 10,
              total: caseTotal,
              showTotal: (t) => `共 ${t} 条用例`,
              onChange: (p) => loadCases(p),
            }}
            locale={{ emptyText: <Empty description="暂无用例" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'runs',
      label: '方案与执行',
      children: (
        <>
          <Card
            className="enterprise-card"
            title="评测方案"
            style={{ marginBottom: 16 }}
            extra={
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={() => {
                  setEditingPlan(null);
                  planForm.resetFields();
                  setPlanModal(true);
                }}
              >
                新建方案
              </Button>
            }
          >
            <Table<EvalPlan>
              rowKey="id"
              dataSource={plans}
              columns={planColumns}
              pagination={false}
              locale={{ emptyText: <Empty description="暂无方案" /> }}
            />
          </Card>
          <Card
            className="enterprise-card"
            title="执行批次"
            extra={
              <Space>
                <Button onClick={() => loadRuns(1)}>刷新</Button>
                <Button
                  type="primary"
                  onClick={() => {
                    runForm.resetFields();
                    runForm.setFieldsValue({ mode: 'fast' });
                    setRunModal(true);
                  }}
                >
                  发起评测
                </Button>
              </Space>
            }
          >
            <Table<EvalRun>
              rowKey="id"
              loading={runLoading}
              dataSource={runs}
              columns={runColumns}
              pagination={{
                current: runPage,
                pageSize: 10,
                total: runTotal,
                showTotal: (t) => `共 ${t} 个批次`,
                onChange: (p) => loadRuns(p),
              }}
              locale={{ emptyText: <Empty description="暂无执行批次" /> }}
            />
          </Card>
        </>
      ),
    },
    {
      key: 'dashboard',
      label: '质量仪表盘',
      children: (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={8}>
              <Card className="enterprise-card">
                <Statistic title="评测批次" value={runTotal} />
              </Card>
            </Col>
            <Col xs={8}>
              <Card className="enterprise-card">
                <Statistic title="平均通过率" value={avgPassRate} suffix="%" />
              </Card>
            </Col>
            <Col xs={8}>
              <Card className="enterprise-card">
                <Statistic title="用例总数" value={caseTotal} />
              </Card>
            </Col>
          </Row>
          <Card title="批次通过率" className="enterprise-card" style={{ marginTop: 16 }}>
            {runs.length ? (
              <ReactECharts option={dashboardOption} style={{ height: 300 }} />
            ) : (
              <Empty description="暂无评测数据" />
            )}
          </Card>
          <Card title="快速评测" className="enterprise-card" style={{ marginTop: 16 }}>
            <Space.Compact style={{ width: '100%', maxWidth: 640 }}>
              <Input
                value={quickQuestion}
                onChange={(e) => setQuickQuestion(e.target.value)}
                placeholder="输入一个问题，调用快速评测"
                onPressEnter={quickEval}
              />
              <Button
                type="primary"
                icon={<ThunderboltOutlined />}
                loading={quicking}
                onClick={quickEval}
              >
                评测
              </Button>
            </Space.Compact>
            {quickResult != null ? (
              <pre
                style={{
                  marginTop: 16,
                  maxHeight: 320,
                  overflow: 'auto',
                  background: '#fafafa',
                  padding: 12,
                  borderRadius: 8,
                  fontSize: 13,
                }}
              >
                {JSON.stringify(quickResult, null, 2)}
              </pre>
            ) : null}
          </Card>
        </>
      ),
    },
    {
      key: 'traces',
      label: '轨迹复盘',
      children: (
        <Card className="enterprise-card">
          <Table<EvalTrace>
            rowKey="id"
            loading={traceLoading}
            dataSource={traces}
            columns={traceColumns}
            pagination={{
              current: tracePage,
              pageSize: 10,
              total: traceTotal,
              showTotal: (t) => `共 ${t} 条轨迹`,
              onChange: (p) => loadTraces(p),
            }}
            locale={{ emptyText: <Empty description="暂无评测轨迹" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'viz',
      label: (
        <Space>
          <DashboardOutlined />
          指标看板
        </Space>
      ),
      children: (
        <>
          <Card
            className="enterprise-card"
            title="指标看板"
            extra={
              <Space wrap>
                <span>评测批次：</span>
                <Select
                  style={{ width: 340 }}
                  value={vizRunId}
                  onChange={setVizRunId}
                  placeholder="选择评测批次"
                  options={vizRuns.map((r) => ({
                    value: r.runId,
                    label: `${r.datasetId ?? 'eval'} · ${r.runId}`,
                  }))}
                />
                <Button
                  icon={<ReloadOutlined />}
                  loading={vizLoading}
                  onClick={() => vizRunId && loadViz(vizRunId)}
                >
                  刷新
                </Button>
              </Space>
            }
          >
            <div style={{ color: '#888', fontSize: 12 }}>
              汇总单次评测的雷达指标、分组表现与逐用例明细；趋势取最近 10 次 run。
            </div>
          </Card>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card title="指标雷达（归一化 0~1）" className="enterprise-card">
                {vizData ? (
                  <ReactECharts option={vizRadarOption} style={{ height: 300 }} notMerge />
                ) : (
                  <Empty description={vizLoading ? '加载中' : '暂无评测数据'} />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card title="分组表现" className="enterprise-card">
                {vizData && vizData.groups.length > 0 ? (
                  <ReactECharts option={vizGroupOption} style={{ height: 300 }} notMerge />
                ) : (
                  <Empty description="暂无分组数据" />
                )}
              </Card>
            </Col>
          </Row>

          <Card title="最近 10 次评测趋势" className="enterprise-card" style={{ marginTop: 16 }}>
            {vizData && vizData.trend.length > 0 ? (
              <ReactECharts option={vizTrendOption} style={{ height: 280 }} notMerge />
            ) : (
              <Empty description="暂无趋势数据" />
            )}
          </Card>

          <Card title="逐用例指标" className="enterprise-card" style={{ marginTop: 16 }}>
            <Table<RunMetricsCase>
              rowKey="id"
              size="small"
              loading={vizLoading}
              columns={vizColumns}
              dataSource={vizData?.cases || []}
              scroll={{ x: 'max-content' }}
              pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
              locale={{ emptyText: <Empty description="暂无用例数据" /> }}
            />
          </Card>
        </>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">评测中心</span>
      </div>
      <Tabs activeKey={tab} onChange={setTab} items={tabItems} />

      <Modal
        title={editingCase ? '编辑用例' : '新建用例'}
        open={caseModal}
        onCancel={() => setCaseModal(false)}
        onOk={submitCase}
        confirmLoading={caseSubmitting}
        destroyOnClose
      >
        <Form form={caseForm} layout="vertical">
          <Form.Item name="groupName" label="分组" rules={[{ required: true, message: '请输入分组' }]}>
            <Input placeholder="用例分组" />
          </Form.Item>
          <Form.Item name="question" label="问题" rules={[{ required: true, message: '请输入问题' }]}>
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="expectedAnswer" label="期望答案">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="expectedDocs" label="期望文档">
            <Input placeholder="可多个，逗号分隔" />
          </Form.Item>
          <Form.Item
            name="enabled"
            label="启用"
            valuePropName="checked"
            rules={[{ required: true, message: '请设置启用状态' }]}
          >
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingPlan ? '编辑方案' : '新建方案'}
        open={planModal}
        onCancel={() => setPlanModal(false)}
        onOk={submitPlan}
        confirmLoading={planSubmitting}
        destroyOnClose
      >
        <Form form={planForm} layout="vertical">
          <Form.Item name="name" label="方案名" rules={[{ required: true, message: '请输入方案名' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="groupName" label="分组">
            <Select
              allowClear
              options={groups.map((g) => ({ label: g, value: g }))}
              placeholder="选择用例分组"
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="发起评测"
        open={runModal}
        onCancel={() => setRunModal(false)}
        onOk={submitRun}
        confirmLoading={runSubmitting}
        destroyOnClose
      >
        <Form form={runForm} layout="vertical">
          <Form.Item name="name" label="批次名称" rules={[{ required: true, message: '请输入批次名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="mode" label="模式">
            <Segmented
              options={[
                { label: '快速', value: 'fast' },
                { label: '深度', value: 'deep' },
              ]}
            />
          </Form.Item>
          <Form.Item name="k" label="召回数量 k">
            <InputNumber min={1} max={20} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`评分：#${scoring?.id ?? ''}`}
        open={scoreModal}
        onCancel={() => setScoreModal(false)}
        onOk={submitScore}
      >
        <InputNumber
          min={0}
          max={100}
          value={scoreValue}
          onChange={(v) => setScoreValue(v ?? 0)}
          style={{ width: '100%' }}
          addonAfter="分"
        />
      </Modal>
    </div>
  );
}
