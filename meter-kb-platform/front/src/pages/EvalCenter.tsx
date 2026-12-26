import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Steps,
  Switch,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import {
  BugOutlined,
  DashboardOutlined,
  DeleteOutlined,
  ExperimentOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SaveOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { ColumnsType } from 'antd/es/table';
import { evalApi, optimizeApi } from '../api';
import { getRunMetrics, listRuns as listRagasRuns } from '../api/evalViz';
import type { RunMetrics, RunMetricsCase } from '../api/evalViz';
import type {
  ChatMode,
  EvalGroupPreset,
  EvalGroupStat,
  EvalOptimizeChange,
  EvalOptimizeSuggestion,
  EvalPlan,
  EvalRadarMetric,
  EvalResultItem,
  EvalRun,
  EvalTrendPoint,
} from '../api/types';
import EvalCasesPage from './EvalCases';
import EvalRunReportModal from '../components/EvalRunReportModal';

/** 指标中文名映射 */
const METRIC_LABELS: Record<string, string> = {
  faithfulness: '忠实度',
  answer_relevancy: '答案相关性',
  context_precision: '上下文精确率',
  context_recall: '上下文召回率',
  answer_correctness: '答案正确性',
  bleu: 'BLEU',
  rougeL: 'ROUGE-L',
  citationAccuracy: '引用准确率',
  hallucinationRate: '幻觉率',
  recallAtK: 'Recall@K',
  passRate: '通过率',
  avgRecall: '平均召回',
  avgPrecision: '平均精确率',
  avgMrr: '平均 MRR',
  avgBleu: '平均 BLEU',
  avgRouge: '平均 ROUGE-L',
  avgCitation: '平均引用准确率',
  avgHallucination: '平均幻觉率',
};

const metricLabel = (key: string) => METRIC_LABELS[key] || key;

/** 规则级别对应的 Tag 颜色 */
const LEVEL_COLOR: Record<string, string> = {
  high: 'red',
  medium: 'orange',
  low: 'blue',
};

const STATUS_META: Record<string, { color: string; label: string }> = {
  RUNNING: { color: 'processing', label: '评测中' },
  DONE: { color: 'success', label: '已完成' },
  FAILED: { color: 'error', label: '失败' },
};

/** 评测中心：质量仪表盘 + 方案设计与执行 + 优化中心 */
export default function EvalCenter() {
  const [dashboard, setDashboard] = useState<Record<string, any> | null>(null);
  const [rulesData, setRulesData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<EvalOptimizeSuggestion[]>([]);
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [selectedRules, setSelectedRules] = useState<string[]>([]);
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [autoMode, setAutoMode] = useState<'suggest' | 'apply'>('suggest');

  // 方案设计与执行
  const [form] = Form.useForm();
  const [schemeLoading, setSchemeLoading] = useState(false);
  const [groups, setGroups] = useState<string[]>([]);
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [runsTotal, setRunsTotal] = useState(0);
  const [runPage, setRunPage] = useState(1);
  const [runSize, setRunSize] = useState(10);
  const [runsLoading, setRunsLoading] = useState(false);
  const [detail, setDetail] = useState<EvalRun | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // 页签受控 + 一键评测结果弹窗
  const [tabKey, setTabKey] = useState('cases');
  const [reportRunId, setReportRunId] = useState<number | null>(null);
  const [quickGroup, setQuickGroup] = useState<string | undefined>(undefined);
  const [quickLoading, setQuickLoading] = useState(false);

  // 评测方案库（参数可复用）
  const [plans, setPlans] = useState<EvalPlan[]>([]);
  const [selectedPlanId, setSelectedPlanId] = useState<number | undefined>();
  const [planModalOpen, setPlanModalOpen] = useState(false);
  const [planName, setPlanName] = useState('');
  const [planSaving, setPlanSaving] = useState(false);
  const [presets, setPresets] = useState<EvalGroupPreset[]>([]);

  // Bad Case 复盘
  const [badCases, setBadCases] = useState<EvalResultItem[]>([]);
  const [badCaseOpen, setBadCaseOpen] = useState(false);
  const [badLoading, setBadLoading] = useState(false);

  // 指标看板（图表可视化）
  const [vizRuns, setVizRuns] = useState<{ id: string; created_at?: string; dataset_name?: string }[]>([]);
  const [vizRunId, setVizRunId] = useState<string | undefined>(undefined);
  const [vizData, setVizData] = useState<RunMetrics | null>(null);
  const [vizLoading, setVizLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [dash, rules] = await Promise.all([optimizeApi.dashboard(50), optimizeApi.rules()]);
      setDashboard(dash);
      setRulesData(rules);
      setAutoEnabled(Boolean(rules?.autoOptimize));
      setAutoMode(rules?.autoOptimizeMode === 'apply' ? 'apply' : 'suggest');
    } finally {
      setLoading(false);
    }
  }, []);

  const loadRuns = useCallback(async (page = 1, size = 10) => {
    setRunsLoading(true);
    try {
      const data = await evalApi.runs({ page, size });
      setRuns(data.records);
      setRunsTotal(data.total);
    } finally {
      setRunsLoading(false);
    }
  }, []);

  const loadPlans = useCallback(async () => {
    try {
      setPlans(await evalApi.plans());
    } catch {
      setPlans([]);
    }
  }, []);

  const loadPresets = useCallback(async () => {
    try {
      setPresets(await evalApi.groupPresets());
    } catch {
      setPresets([]);
    }
  }, []);

  /** 拉取单次评测的图表指标 */
  const loadViz = useCallback(async (runId: string) => {
    setVizLoading(true);
    try {
      setVizData(await getRunMetrics(runId));
    } catch {
      setVizData(null);
    } finally {
      setVizLoading(false);
    }
  }, []);

  /** 拉取评测历史，默认选中最近一次 */
  const loadVizRuns = useCallback(async () => {
    try {
      const rs = await listRagasRuns(50);
      setVizRuns(rs || []);
      if (rs && rs.length > 0) {
        setVizRunId((cur) => cur ?? rs[0].id);
      }
    } catch {
      setVizRuns([]);
    }
  }, []);

  useEffect(() => {
    load();
    loadRuns();
    loadPlans();
    loadPresets();
    loadVizRuns();
    evalApi
      .groups()
      .then((gs) => setGroups(gs || []))
      .catch(() => setGroups([]));
  }, [load, loadRuns, loadPlans, loadPresets, loadVizRuns]);

  // 选中 run 变化时拉取指标
  useEffect(() => {
    if (vizRunId) loadViz(vizRunId);
  }, [vizRunId, loadViz]);

  // 有评测在跑时自动刷新批次状态
  const hasRunning = runs.some((r) => r.status === 'RUNNING');
  useEffect(() => {
    if (!hasRunning) return;
    const timer = setInterval(() => loadRuns(runPage, runSize), 3000);
    return () => clearInterval(timer);
  }, [hasRunning, runPage, runSize, loadRuns]);

  const trend: EvalTrendPoint[] = dashboard?.trend || [];
  const radar: EvalRadarMetric[] = dashboard?.radar || [];
  const latest = dashboard?.latest || null;
  const cases: EvalResultItem[] = latest?.cases || [];
  const groupsStat: Record<string, EvalGroupStat> = dashboard?.groups || {};
  const runCount = dashboard?.runCount ?? 0;
  const caseTotal = presets.reduce((s, p) => s + p.caseCount, 0);

  /** 最新通过率（优先取 latest.summary，其次取趋势最后一个点） */
  const passRate = useMemo(() => {
    const v = latest?.summary?.passRate ?? trend[trend.length - 1]?.passRate;
    return v == null ? null : Math.round(v * 100);
  }, [latest, trend]);

  /** 最新平均分：雷达各指标 avg 的均值 */
  const avgScore = useMemo(() => {
    const vals = radar.map((r) => r.avg).filter((v) => v != null);
    if (vals.length === 0) return null;
    return Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 100);
  }, [radar]);

  /** 趋势图中出现的指标（去掉 runId/time/passRate 后按出现顺序去重） */
  const trendMetrics = useMemo(() => {
    const keys: string[] = ['passRate'];
    for (const point of trend) {
      for (const k of Object.keys(point)) {
        if (k === 'runId' || k === 'time' || k === 'passRate') continue;
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [trend]);

  /** 趋势折线图配置 */
  const trendOption = useMemo(
    () => ({
      tooltip: { trigger: 'axis' as const },
      legend: { data: trendMetrics.map(metricLabel), top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category' as const,
        boundaryGap: false,
        data: trend.map((p) => String(p.time || '').slice(5, 16)),
      },
      yAxis: { type: 'value' as const, min: 0, max: 1 },
      series: trendMetrics.map((m) => ({
        name: metricLabel(m),
        type: 'line' as const,
        smooth: true,
        connectNulls: true,
        data: trend.map((p) => p[m]),
      })),
    }),
    [trend, trendMetrics],
  );

  /** 指标雷达图配置 */
  const radarOption = useMemo(() => {
    const usable = radar.filter((r) => r.avg != null);
    return {
      tooltip: {},
      legend: { data: ['平均', '最低', '最高'], top: 0 },
      radar: {
        indicator: usable.map((r) => ({ name: metricLabel(r.metric), max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar' as const,
          data: [
            { value: usable.map((r) => r.avg), name: '平均' },
            { value: usable.map((r) => r.min), name: '最低' },
            { value: usable.map((r) => r.max), name: '最高' },
          ],
        },
      ],
    };
  }, [radar]);

  /** 分组通过率柱状图配置 */
  const groupOption = useMemo(() => {
    const names = Object.keys(groupsStat);
    return {
      tooltip: { trigger: 'axis' as const },
      grid: { left: 44, right: 20, top: 24, bottom: 28 },
      xAxis: { type: 'category' as const, data: names },
      yAxis: { type: 'value' as const, min: 0, max: 100, name: '%' },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 42,
          itemStyle: { color: '#1677ff', borderRadius: [4, 4, 0, 0] },
          data: names.map((n) => {
            const rate = groupsStat[n]?.passRate;
            return rate == null ? 0 : Math.round(rate * 100);
          }),
        },
      ],
    };
  }, [groupsStat]);

  /** 看板雷达图：Recall@K / MRR / Precision@K / ROUGE-L / 引用准确率 / 通过率（归一化 0~1） */
  const vizRadarOption = useMemo(() => {
    const avg = vizData?.summary?.avg || {};
    const raw: { name: string; value: number | null }[] = [
      { name: 'Recall@K', value: avg.recallAtK ?? null },
      { name: 'MRR', value: avg.mrr ?? null },
      { name: 'Precision@K', value: avg.precisionAtK ?? null },
      { name: 'ROUGE-L', value: avg.rougeL ?? null },
      { name: '引用准确率', value: avg.citationAccuracy ?? null },
      { name: '忠实度', value: avg.faithfulness ?? null },
      { name: '答案相关性', value: avg.answer_relevancy ?? null },
      { name: '上下文精确率', value: avg.context_precision ?? null },
      { name: '答案正确性', value: avg.answer_correctness ?? null },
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

  /** 看板分组柱状图：各分组 passRate / avgRecall */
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

  /** 看板趋势折线图：最近 10 次 run 的 passRate / MRR */
  const vizTrendOption = useMemo(() => {
    const trend = vizData?.trend || [];
    return {
      tooltip: { trigger: 'axis' as const },
      legend: { data: ['通过率', 'MRR'], top: 0 },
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

  /** 看板逐用例指标表（可排序） */
  const vizColumns: ColumnsType<RunMetricsCase> = useMemo(
    () => [
      {
        title: '用例ID',
        dataIndex: 'id',
        width: 90,
        sorter: (a, b) => String(a.id).localeCompare(String(b.id)),
      },
      {
        title: '分组',
        dataIndex: 'group',
        width: 100,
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
        title: 'nDCG@K',
        dataIndex: 'ndcgAtK',
        width: 100,
        sorter: (a, b) => (a.ndcgAtK ?? -1) - (b.ndcgAtK ?? -1),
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
        title: '引用准确率',
        dataIndex: 'citationAccuracy',
        width: 100,
        sorter: (a, b) => (a.citationAccuracy ?? -1) - (b.citationAccuracy ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: '幻觉率',
        dataIndex: 'hallucinationRate',
        width: 90,
        sorter: (a, b) => (a.hallucinationRate ?? -1) - (b.hallucinationRate ?? -1),
        render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
      },
      {
        title: '通过',
        dataIndex: 'passed',
        width: 80,
        sorter: (a, b) => Number(a.passed) - Number(b.passed),
        render: (v: boolean) => (
          <Tag color={v ? 'success' : 'error'}>{v ? '通过' : '未通过'}</Tag>
        ),
      },
    ],
    [],
  );

  /** 用例得分表：question + 各指标 + 来源 */
  const caseMetricKeys = useMemo(() => {
    const keys: string[] = [];
    for (const c of cases) {
      for (const k of Object.keys(c.scores || {})) {
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [cases]);

  const caseColumns: ColumnsType<any> = [
    { title: '用例ID', dataIndex: 'caseId', width: 90 },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    ...caseMetricKeys.map((k) => ({
      title: metricLabel(k),
      key: `score_${k}`,
      width: 110,
      render: (_: unknown, r: EvalResultItem) => {
        const v = r.scores?.[k];
        return v == null ? '-' : Number(v).toFixed(3);
      },
    })),
    {
      title: '来源',
      key: 'source',
      width: 120,
      render: (_: unknown, r: EvalResultItem) => r.source || r.dataset || r.group || '-',
    },
  ];

  const ruleColumns: ColumnsType<any> = [
    { title: '规则ID', dataIndex: 'id', width: 150 },
    { title: '名称', dataIndex: 'name', width: 180 },
    {
      title: '级别',
      dataIndex: 'level',
      width: 90,
      render: (v: string) => <Tag color={LEVEL_COLOR[v] || 'default'}>{v}</Tag>,
    },
    { title: '指标', dataIndex: 'metric', width: 150, render: (v: string) => metricLabel(v) },
    { title: '命中条件', dataIndex: 'condition', width: 200 },
    { title: '原因', dataIndex: 'reason', ellipsis: true },
  ];

  const runColumns: ColumnsType<EvalRun> = [
    { title: '批次名称', dataIndex: 'name', ellipsis: true },
    {
      title: '评测方案',
      dataIndex: 'planName',
      width: 150,
      render: (v: string) =>
        v ? <Tag color="geekblue">{v}</Tag> : <span style={{ color: '#999' }}>临时执行</span>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (s: string) => {
        const m = STATUS_META[s] || { color: 'default', label: s };
        return <Tag color={m.color}>{m.label}</Tag>;
      },
    },
    {
      title: '模式',
      dataIndex: 'mode',
      width: 90,
      render: (m: string) => <Tag>{m}</Tag>,
    },
    { title: 'K', dataIndex: 'k', width: 60 },
    { title: '用例数', dataIndex: 'caseCount', width: 90 },
    {
      title: '通过率',
      dataIndex: 'passRate',
      width: 100,
      render: (v: number | null) => (v == null ? '-' : `${Math.round(v * 100)}%`),
    },
    { title: '创建时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 150,
      render: (_, r) => (
        <Space>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => showDetail(r.id)}>
            查看
          </Button>
          <Popconfirm title="确定删除该评测批次？" onConfirm={() => handleDeleteRun(r.id)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  /** 生成优化建议（只读） */
  const handleSuggest = async () => {
    setSuggestLoading(true);
    try {
      const runId = latest?.runId;
      const res = await optimizeApi.suggest(runId ? String(runId) : undefined);
      setSuggestions(res.suggestions || []);
      if ((res.suggestions || []).length === 0) {
        message.info('当前指标未命中任何优化规则');
      } else {
        message.success(`已生成 ${(res.suggestions || []).length} 条优化建议`);
      }
    } catch {
      // 拦截器已提示
    } finally {
      setSuggestLoading(false);
    }
  };

  /** 一键应用：优先应用勾选的规则，未勾选则应用全部 */
  const handleApply = async () => {
    if (suggestions.length === 0) {
      message.warning('请先生成优化建议');
      return;
    }
    const ruleIds = selectedRules.length > 0 ? selectedRules : suggestions.map((s) => s.ruleId).filter((x): x is string => Boolean(x));
    setApplyLoading(true);
    try {
      const res = await optimizeApi.apply(latest?.runId ? String(latest.runId) : undefined, ruleIds);
      message.success(`已应用 ${res.applied ?? 0} 条规则，涉及配置段：${(res.savedSections || []).join('、') || '无'}`);
      setSuggestions([]);
      setSelectedRules([]);
      await load();
    } catch {
      // 拦截器已提示
    } finally {
      setApplyLoading(false);
    }
  };

  /** 切换自动优化开关 */
  const handleAutoChange = async (checked: boolean) => {
    setAutoEnabled(checked);
    try {
      await optimizeApi.auto(checked, autoMode);
      message.success(checked ? '已开启自动优化' : '已关闭自动优化');
    } catch {
      setAutoEnabled(!checked);
    }
  };

  /** 切换自动优化模式 */
  const handleModeChange = async (mode: 'suggest' | 'apply') => {
    setAutoMode(mode);
    try {
      await optimizeApi.auto(autoEnabled, mode);
    } catch {
      setAutoMode(mode === 'apply' ? 'suggest' : 'apply');
    }
  };

  /** 一键评测：默认参数直接发起，结果在弹窗中轮询展示 */
  const handleQuickRun = async () => {
    if (caseTotal === 0) {
      message.warning('暂无启用的评测用例，请先在用例集中创建或从对话沉淀');
      return;
    }
    setQuickLoading(true);
    try {
      const run = await evalApi.quickRun(quickGroup);
      setReportRunId(run.id);
      loadRuns(1, runSize);
      load();
    } catch {
      // 拦截器已提示
    } finally {
      setQuickLoading(false);
    }
  };

  /** 执行评测方案 */
  const handleRun = async (values: {
    name?: string;
    mode: ChatMode;
    k: number;
    group?: string;
  }) => {
    setSchemeLoading(true);
    try {
      await evalApi.createRun({
        name: values.name,
        mode: values.mode,
        k: values.k,
        group: values.group,
        planId: selectedPlanId,
        planName: selectedPlanId ? undefined : values.name,
      });
      message.success('评测方案已创建，正在后台执行');
      form.resetFields();
      setRunPage(1);
      await loadRuns(1, runSize);
    } catch {
      // 拦截器已提示
    } finally {
      setSchemeLoading(false);
    }
  };

  /** 选择已保存方案：自动带入模式 / Top-K / 分组 */
  const handleApplyPlan = async (id?: number) => {
    if (!id) {
      setSelectedPlanId(undefined);
      return;
    }
    try {
      const p = await evalApi.planDetail(id);
      setSelectedPlanId(p.id);
      form.setFieldsValue({
        name: p.name,
        mode: p.mode,
        k: p.k,
        group: p.groupName || undefined,
      });
      message.success(`已载入方案「${p.name}」，可直接执行`);
    } catch {
      // 拦截器已提示
    }
  };

  /** 把当前表单参数保存为可复用方案 */
  const handleSavePlan = async () => {
    if (!planName.trim()) {
      message.warning('请填写方案名称');
      return;
    }
    const values = form.getFieldsValue();
    setPlanSaving(true);
    try {
      await evalApi.createPlan({
        name: planName.trim(),
        mode: values.mode || 'deep',
        k: values.k ?? 5,
        groupName: values.group,
        caseIds: [],
      });
      message.success('方案已保存，可在「已保存方案」中复用');
      setPlanModalOpen(false);
      setPlanName('');
      await loadPlans();
    } catch {
      // 拦截器已提示
    } finally {
      setPlanSaving(false);
    }
  };

  /** 删除方案 */
  const handleDeletePlan = async (id: number) => {
    try {
      await evalApi.deletePlan(id);
      if (selectedPlanId === id) setSelectedPlanId(undefined);
      message.success('已删除评测方案');
      await loadPlans();
    } catch {
      // 拦截器已提示
    }
  };

  /** 提取最近批次的未通过用例，用于 Bad Case 复盘 */
  const openBadCases = async () => {
    if (!latest?.runId) {
      message.info('暂无评测批次，请先执行一次评测');
      return;
    }
    setBadLoading(true);
    try {
      const d = await evalApi.runDetail(latest.runId);
      const failed = (d.results || []).filter((r: EvalResultItem) => !r.passed);
      setBadCases(failed);
      setBadCaseOpen(true);
      if (failed.length === 0) {
        message.success('最近批次全部通过，没有 Bad Case');
      }
    } catch {
      // 拦截器已提示
    } finally {
      setBadLoading(false);
    }
  };

  const showDetail = async (id: number) => {
    setDetailLoading(true);
    try {
      setDetail(await evalApi.runDetail(id));
    } catch {
      // 拦截器已提示
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDeleteRun = async (id: number) => {
    try {
      await evalApi.deleteRun(id);
      message.success('已删除评测批次');
      await loadRuns(runPage, runSize);
      await load();
    } catch {
      // 拦截器已提示
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">评测中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            设计评测方案、一键执行评测、查看批次结果，并用 RAGAS 指标趋势与自动优化持续改进质量。
          </Typography.Text>
          <Steps
            size="small"
            style={{ marginTop: 12, maxWidth: 900 }}
            items={[
              {
                title: '① 沉淀用例',
                description: caseTotal > 0 ? `${caseTotal} 条用例` : '从对话或文件沉淀',
                status: caseTotal > 0 ? 'finish' : 'process',
              },
              {
                title: '② 选择方案',
                description: plans.length > 0 ? `${plans.length} 个已保存` : '参数可保存复用',
                status: plans.length > 0 ? 'finish' : 'wait',
              },
              {
                title: '③ 执行评测',
                description: runCount > 0 ? `${runCount} 个批次` : '一键发起',
                status: runCount > 0 ? 'finish' : 'wait',
              },
              {
                title: '④ Bad Case 复盘',
                description: passRate == null ? '待评测' : `通过率 ${passRate}%`,
                status: passRate != null ? 'finish' : 'wait',
              },
              {
                title: '⑤ 优化闭环',
                description: autoEnabled ? '已开启自动优化' : '生成建议并应用',
                status: autoEnabled ? 'finish' : 'wait',
              },
            ]}
          />
          <Space style={{ flexWrap: 'wrap' }} size={[12, 8]}>
            <Select
              allowClear
              value={quickGroup}
              onChange={(v) => setQuickGroup(v)}
              style={{ width: 200 }}
              placeholder="全部启用用例"
              options={groups.map((g) => ({ value: g, label: g }))}
            />
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={quickLoading}
              disabled={caseTotal === 0}
              onClick={handleQuickRun}
            >
              一键评测
            </Button>
            <Button
              icon={<ReloadOutlined />}
              onClick={() => {
                load();
                loadRuns(runPage, runSize);
              }}
              loading={loading}
            >
              刷新
            </Button>
            {caseTotal === 0 && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                暂无启用用例，先到「用例集」创建或从对话沉淀
              </Typography.Text>
            )}
          </Space>
        </Space>
      </Card>

      <Row gutter={16}>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">累计评测批次</div>
            <div className="stat-value">{runCount}</div>
            <div className="stat-sub">近 50 次历史批次</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">最新通过率</div>
            <div className="stat-value">{passRate == null ? '-' : `${passRate}%`}</div>
            <div className="stat-sub">最近一次评测</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">最新平均分</div>
            <div className="stat-value">{avgScore == null ? '-' : avgScore}</div>
            <div className="stat-sub">雷达指标均值（百分制）</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">自动优化</div>
            <div className="stat-value" style={{ fontSize: 20 }}>
              {autoEnabled ? (autoMode === 'apply' ? '自动应用' : '仅建议') : '已关闭'}
            </div>
            <div className="stat-sub">评测后按规则处理</div>
          </Card>
        </Col>
      </Row>

      <Tabs
        activeKey={tabKey}
        onChange={setTabKey}
        items={[
          {
            key: 'cases',
            label: (
              <Space>
                <ExperimentOutlined />
                用例集
              </Space>
            ),
            children: <EvalCasesPage />,
          },
          {
            key: 'runs',
            label: (
              <Space>
                <ExperimentOutlined />
                方案设计与执行
                {hasRunning ? <Badge status="processing" /> : null}
              </Space>
            ),
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Card className="enterprise-card" title="评测方案配置">
                  <Form
                    form={form}
                    layout="inline"
                    onFinish={handleRun}
                    initialValues={{ mode: 'deep' as ChatMode, k: 5 }}
                  >
                    <Form.Item
                      name="name"
                      label="批次名称"
                      tooltip="本次评测批次的名称，仅用于历史对比"
                    >
                      <Input placeholder="如：召回质量回归 V2" style={{ width: 200 }} />
                    </Form.Item>
                    <Form.Item
                      name="mode"
                      label="检索模式"
                      rules={[{ required: true }]}
                      tooltip="fast 仅向量粗召回；deep 混合检索+重排；auto 自动选择"
                    >
                      <Select
                        style={{ width: 130 }}
                        options={[
                          { value: 'fast', label: 'fast 粗召回' },
                          { value: 'deep', label: 'deep 精排' },
                          { value: 'auto', label: 'auto 自动' },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item
                      name="k"
                      label="召回 Top-K"
                      tooltip="召回文档条数：越大召回越全，但上下文噪声越高"
                    >
                      <InputNumber min={1} max={20} style={{ width: 90 }} />
                    </Form.Item>
                    <Form.Item
                      name="group"
                      label="用例分组"
                      tooltip="按业务场景分组执行，便于定位是哪类问题退化；不选则跑全部启用用例"
                    >
                      <Select
                        allowClear
                        placeholder="全部启用用例"
                        style={{ width: 180 }}
                        options={groups.map((g) => ({ value: g, label: g }))}
                      />
                    </Form.Item>
                    <Form.Item>
                      <Button
                        type="primary"
                        htmlType="submit"
                        icon={<PlayCircleOutlined />}
                        loading={schemeLoading}
                      >
                        执行评测
                      </Button>
                    </Form.Item>
                  </Form>

                  <Space style={{ marginTop: 12 }} wrap size={[12, 8]}>
                    <span>已保存方案：</span>
                    <Select
                      style={{ width: 220 }}
                      allowClear
                      placeholder="选择方案，自动带入参数"
                      value={selectedPlanId}
                      onChange={handleApplyPlan}
                      options={plans.map((p) => ({ value: p.id, label: p.name }))}
                    />
                    <Button
                      danger
                      disabled={!selectedPlanId}
                      onClick={() => selectedPlanId && handleDeletePlan(selectedPlanId)}
                    >
                      删除方案
                    </Button>
                    <Button
                      icon={<SaveOutlined />}
                      onClick={() => {
                        setPlanName(form.getFieldValue('name') || '');
                        setPlanModalOpen(true);
                      }}
                    >
                      保存为方案
                    </Button>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      方案 = 一组可复用的检索参数（模式 / Top-K / 分组），执行时自动关联到批次，便于横向对比。
                    </Typography.Text>
                  </Space>
                </Card>

                <Card
                  className="enterprise-card"
                  size="small"
                  title="业务分组说明（点击即可按该分组执行）"
                >
                  <Space wrap size={[8, 8]}>
                    {presets.length === 0 ? (
                      <Typography.Text type="secondary">暂无分组预设</Typography.Text>
                    ) : (
                      presets.map((p) => (
                        <Tooltip key={p.name} title={p.description}>
                          <Button
                            onClick={() => form.setFieldValue('group', p.name)}
                            style={{ marginBottom: 8 }}
                          >
                            {p.name} · {p.caseCount} 条
                          </Button>
                        </Tooltip>
                      ))
                    )}
                  </Space>
                  <div>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      分组通过率会汇总到「质量仪表盘」，用于快速定位是哪一类业务问题退化了。
                    </Typography.Text>
                  </div>
                </Card>

                <Card
                  className="enterprise-card"
                  title={`评测批次（${runsTotal}）`}
                  extra={
                    <Button icon={<ReloadOutlined />} onClick={() => loadRuns(runPage, runSize)}>
                      刷新
                    </Button>
                  }
                >
                  <Table
                    rowKey="id"
                    size="small"
                    loading={runsLoading}
                    columns={runColumns}
                    dataSource={runs}
                    pagination={{
                      current: runPage,
                      pageSize: runSize,
                      total: runsTotal,
                      showSizeChanger: true,
                      showTotal: (t) => `共 ${t} 个批次`,
                      onChange: (p, s) => {
                        setRunPage(p);
                        setRunSize(s);
                      },
                    }}
                    locale={{ emptyText: <Empty description="暂无评测批次，请在上方创建评测方案" /> }}
                  />
                </Card>
              </Space>
            ),
          },
          {
            key: 'dashboard',
            label: '质量仪表盘',
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Row gutter={16}>
                  <Col xs={24} lg={12}>
                    <Card title="指标趋势" className="enterprise-card">
                      {trend.length === 0 ? (
                        <Empty description="暂无评测数据" />
                      ) : (
                        <ReactECharts option={trendOption} style={{ height: 300 }} notMerge />
                      )}
                    </Card>
                  </Col>
                  <Col xs={24} lg={12}>
                    <Card title="指标雷达" className="enterprise-card">
                      {radar.length === 0 ? (
                        <Empty description="暂无评测数据" />
                      ) : (
                        <ReactECharts option={radarOption} style={{ height: 300 }} notMerge />
                      )}
                    </Card>
                  </Col>
                </Row>

                <Card title="分组通过率" className="enterprise-card">
                  {Object.keys(groupsStat).length === 0 ? (
                    <Empty description="暂无分组数据" />
                  ) : (
                    <ReactECharts option={groupOption} style={{ height: 280 }} notMerge />
                  )}
                </Card>

                <Card
                  className="enterprise-card"
                  title="Bad Case 复盘"
                  extra={
                    <Button
                      icon={<BugOutlined />}
                      loading={badLoading}
                      disabled={!latest?.runId}
                      onClick={openBadCases}
                    >
                      提取最近批次未通过用例
                    </Button>
                  }
                >
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    从最近一次评测中提取未通过用例，定位是召回缺失、答案错误还是引用错误；
                    修复后可回到「用例集」补充期望召回文档，形成回归基线。
                  </Typography.Text>
                </Card>

                <Card title="最新批次用例得分" className="enterprise-card">
                  <Table
                    rowKey={(row: EvalResultItem, index?: number) => String(row?.caseId ?? row?.id ?? index ?? '')}
                    size="small"
                    loading={loading}
                    columns={caseColumns}
                    dataSource={cases}
                    scroll={{ x: 'max-content' }}
                    pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
                    locale={{ emptyText: <Empty description="暂无用例数据" /> }}
                  />
                </Card>
              </Space>
            ),
          },
          {
            key: 'metrics',
            label: (
              <Space>
                <DashboardOutlined />
                指标看板
              </Space>
            ),
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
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
                          value: r.id,
                          label: `${String(r.created_at || '').slice(0, 16)} · ${
                            r.dataset_name || r.id.slice(0, 8)
                          }`,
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
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    汇总单次评测的雷达指标、分组表现与逐用例明细；趋势取该数据集最近 10 次 run。
                  </Typography.Text>
                </Card>

                <Row gutter={16}>
                  <Col xs={24} lg={12}>
                    <Card title="指标雷达（归一化 0~1）" className="enterprise-card">
                      {!vizData ? (
                        <Empty description={vizLoading ? '加载中' : '暂无评测数据'} />
                      ) : (
                        <ReactECharts option={vizRadarOption} style={{ height: 300 }} notMerge />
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

                <Card title="最近 10 次评测趋势" className="enterprise-card">
                  {vizData && vizData.trend.length > 0 ? (
                    <ReactECharts option={vizTrendOption} style={{ height: 280 }} notMerge />
                  ) : (
                    <Empty description="暂无趋势数据" />
                  )}
                </Card>

                <Card title="逐用例指标" className="enterprise-card">
                  <Table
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
              </Space>
            ),
          },
          {
            key: 'optimize',
            label: '优化中心',
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Card
                  className="enterprise-card"
                  title="优化规则"
                  extra={
                    <Space wrap>
                      <Button
                        icon={<ReloadOutlined />}
                        onClick={load}
                        loading={loading}
                      >
                        刷新
                      </Button>
                      <Button
                        type="primary"
                        ghost
                        icon={<ThunderboltOutlined />}
                        loading={suggestLoading}
                        onClick={handleSuggest}
                      >
                        生成建议
                      </Button>
                      <Button
                        type="primary"
                        loading={applyLoading}
                        disabled={suggestions.length === 0}
                        onClick={handleApply}
                      >
                        一键应用{suggestions.length > 0 ? `（${selectedRules.length || suggestions.length} 条）` : ''}
                      </Button>
                    </Space>
                  }
                >
                  <div style={{ marginBottom: 12 }}>
                    <Space>
                      <span>自动优化：</span>
                      <Switch checked={autoEnabled} onChange={handleAutoChange} />
                      <Select
                        size="small"
                        style={{ width: 120 }}
                        value={autoMode}
                        onChange={handleModeChange}
                        options={[
                          { value: 'suggest', label: '仅建议' },
                          { value: 'apply', label: '自动应用' },
                        ]}
                      />
                    </Space>
                  </div>
                  <Table
                    rowKey="id"
                    size="small"
                    loading={loading}
                    columns={ruleColumns}
                    dataSource={rulesData?.rules || []}
                    rowSelection={{
                      type: 'checkbox',
                      selectedRowKeys: selectedRules,
                      onChange: (keys) => setSelectedRules(keys as string[]),
                    }}
                    pagination={false}
                    locale={{ emptyText: <Empty description="暂无规则" /> }}
                  />
                </Card>

                <Card className="enterprise-card" title="优化建议">
                  {suggestions.length === 0 ? (
                    <Empty description="点击「生成建议」查看当前评测命中的优化动作" />
                  ) : (
                    <List
                      dataSource={suggestions}
                      renderItem={(s) => (
                        <List.Item>
                          <List.Item.Meta
                            title={
                              <Space>
                                <span>{s.name}</span>
                                <Tag color={LEVEL_COLOR[s.level ?? ''] || 'default'}>{s.level}</Tag>
                                <Tag>{metricLabel(s.metric ?? '')}</Tag>
                              </Space>
                            }
                            description={
                              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                  观测值 {s.observed ?? '-'} / 阈值 {s.threshold ?? '-'} · {s.reason}
                                </Typography.Text>
                                <List
                                  size="small"
                                  dataSource={s.changes || []}
                                  renderItem={(c: EvalOptimizeChange) => (
                                    <List.Item style={{ padding: '2px 0' }}>
                                      <Typography.Text style={{ fontSize: 12 }}>
                                        <Tag>{c.section}{c.mode ? ` · ${c.mode}` : ''}</Tag>
                                        <code>{c.key}</code>：<span style={{ color: '#cf1322' }}>{String(c.old)}</span>
                                        {' → '}
                                        <span style={{ color: '#389e0d' }}>{String(c.new)}</span>
                                        {c.desc ? `（${c.desc}）` : ''}
                                      </Typography.Text>
                                    </List.Item>
                                  )}
                                />
                              </Space>
                            }
                          />
                        </List.Item>
                      )}
                    />
                  )}
                </Card>

                {dashboard?.gateRules && (
                  <Alert
                    type="info"
                    showIcon
                    message="质量门禁规则"
                    description={
                      <span>
                        {Object.entries(dashboard.gateRules)
                          .map(([k, v]: [string, any]) => `${metricLabel(k)} ${v.op} ${v.threshold}`)
                          .join('；')}
                      </span>
                    }
                  />
                )}
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={!!detail}
        title={detail ? `评测批次：${detail.name}` : '评测批次详情'}
        width={1000}
        footer={null}
        onCancel={() => setDetail(null)}
      >
        {detail && (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Descriptions bordered size="small" column={4}>
              <Descriptions.Item label="状态">
                <Tag color={(STATUS_META[detail.status] || {}).color}>
                  {(STATUS_META[detail.status] || {}).label || detail.status}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="模式">{detail.mode}</Descriptions.Item>
              <Descriptions.Item label="K">{detail.k}</Descriptions.Item>
              <Descriptions.Item label="用例数">{detail.caseCount}</Descriptions.Item>
              <Descriptions.Item label="通过率">
                {detail.passRate == null ? '-' : `${Math.round(detail.passRate * 100)}%`}
              </Descriptions.Item>
              <Descriptions.Item label="平均召回">
                {detail.avgRecall == null ? '-' : Number(detail.avgRecall).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均精确率">
                {detail.avgPrecision == null ? '-' : Number(detail.avgPrecision).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均 MRR">
                {detail.avgMrr == null ? '-' : Number(detail.avgMrr).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均 BLEU">
                {detail.avgBleu == null ? '-' : Number(detail.avgBleu).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均 ROUGE-L">
                {detail.avgRouge == null ? '-' : Number(detail.avgRouge).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均引用准确率">
                {detail.avgCitation == null ? '-' : Number(detail.avgCitation).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均幻觉率">
                {detail.avgHallucination == null ? '-' : Number(detail.avgHallucination).toFixed(3)}
              </Descriptions.Item>
              <Descriptions.Item label="错误信息" span={4}>
                {detail.errorMsg || '—'}
              </Descriptions.Item>
            </Descriptions>

            <Table
              rowKey={(r) => String(r.id ?? Math.random())}
              size="small"
              loading={detailLoading}
              dataSource={detail.results || []}
              scroll={{ x: 'max-content' }}
              pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
              locale={{ emptyText: <Empty description="暂无明细" /> }}
              columns={[
                { title: '问题', dataIndex: 'question', ellipsis: true, width: 240 },
                { title: '分组', dataIndex: 'groupName', width: 100 },
                {
                  title: '通过',
                  dataIndex: 'passed',
                  width: 80,
                  render: (v: boolean) => <Tag color={v ? 'success' : 'error'}>{v ? '通过' : '未通过'}</Tag>,
                },
                {
                  title: '召回@K',
                  dataIndex: 'recallAtK',
                  width: 90,
                  render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
                },
                {
                  title: '幻觉率',
                  dataIndex: 'hallucinationRate',
                  width: 90,
                  render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
                },
                {
                  title: '耗时',
                  dataIndex: 'latencyMs',
                  width: 90,
                  render: (v: number | null) => (v == null ? '-' : `${v} ms`),
                },
                { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
                { title: '错误', dataIndex: 'errorMsg', ellipsis: true },
              ]}
            />
          </Space>
        )}
      </Modal>

      <Modal
        title="保存为评测方案"
        open={planModalOpen}
        onOk={handleSavePlan}
        onCancel={() => setPlanModalOpen(false)}
        okText="保存"
        cancelText="取消"
        confirmLoading={planSaving}
        destroyOnClose
      >
        <Form layout="vertical">
          <Form.Item label="方案名称" required>
            <Input
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              placeholder="如：召回质量回归基线"
              maxLength={64}
            />
          </Form.Item>
        </Form>
        <Alert
          type="info"
          showIcon
          message="保存后可在「已保存方案」中一键复用；评测批次会自动记录方案名称，便于横向对比不同参数的效果。"
        />
      </Modal>

      <Modal
        title="Bad Case 复盘（最近批次未通过用例）"
        open={badCaseOpen}
        width={1000}
        footer={null}
        onCancel={() => setBadCaseOpen(false)}
      >
        <Table
          rowKey={(row: EvalResultItem, index?: number) => String(row?.id ?? row?.caseId ?? index ?? '')}
          size="small"
          loading={badLoading}
          dataSource={badCases}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          locale={{ emptyText: <Empty description="最近批次没有未通过用例" /> }}
          columns={[
            { title: '问题', dataIndex: 'question', ellipsis: true, width: 240 },
            { title: '分组', dataIndex: 'groupName', width: 100 },
            {
              title: '召回@K',
              dataIndex: 'recallAtK',
              width: 90,
              render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
            },
            {
              title: '幻觉率',
              dataIndex: 'hallucinationRate',
              width: 90,
              render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
            },
            {
              title: '耗时',
              dataIndex: 'latencyMs',
              width: 90,
              render: (v: number | null) => (v == null ? '-' : `${v} ms`),
            },
            { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
            { title: '错误', dataIndex: 'errorMsg', ellipsis: true },
          ]}
        />
      </Modal>

      <EvalRunReportModal
        runId={reportRunId}
        title="一键评测结果"
        onClose={() => {
          setReportRunId(null);
          loadRuns(runPage, runSize);
          load();
        }}
        onViewReport={() => {
          setReportRunId(null);
          setTabKey('dashboard');
        }}
        viewReportLabel="查看质量仪表盘"
      />
    </Space>
  );
}
