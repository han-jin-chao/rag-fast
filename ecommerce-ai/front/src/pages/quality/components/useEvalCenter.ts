import { useEffect, useState } from 'react';
import { Form, message } from 'antd';
import { evalApi } from '../../../api';
import { getRunMetrics, listRuns as listEvalRuns } from '../../../api/evalViz';
import type { EvalRunBrief, RunMetrics } from '../../../api/evalViz';
import type { EvalCase, EvalPlan, EvalRun, EvalTrace } from '../../../api/types';

/** 每页条数：与后端默认分页一致 */
export const PAGE_SIZE = 10;

/** 评测中心分栏 */
export type EvalTab = 'cases' | 'runs' | 'dashboard' | 'traces' | 'viz';

/** 用例表单值 */
export interface CaseFormValues {
  id?: number;
  groupName: string;
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: boolean;
}

/** 方案表单值 */
export interface PlanFormValues {
  id?: number;
  name: string;
  groupName?: string;
}

/** 执行批次表单值 */
export interface RunFormValues {
  name: string;
  mode: string;
  k?: number;
}

/**
 * 评测中心共享状态与操作。
 * 桌面端与移动端共用同一份逻辑（用例 / 方案 / 执行 / 评分 / 运行记录 / 指标看板），
 * 避免两套页面各自维护一份状态导致行为漂移。
 */
export function useEvalCenter() {
  const [tab, setTab] = useState<EvalTab>('cases');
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
  const [caseForm] = Form.useForm<CaseFormValues>();

  // 方案与执行
  const [plans, setPlans] = useState<EvalPlan[]>([]);
  const [planModal, setPlanModal] = useState(false);
  const [planSubmitting, setPlanSubmitting] = useState(false);
  const [editingPlan, setEditingPlan] = useState<EvalPlan | null>(null);
  const [planForm] = Form.useForm<PlanFormValues>();
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [runTotal, setRunTotal] = useState(0);
  const [runPage, setRunPage] = useState(1);
  const [runLoading, setRunLoading] = useState(false);
  const [runModal, setRunModal] = useState(false);
  const [runSubmitting, setRunSubmitting] = useState(false);
  const [runForm] = Form.useForm<RunFormValues>();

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

  // 指标看板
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
      const data = await evalApi.cases({ page: p, size: PAGE_SIZE, groupName: groupName || undefined });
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
      const data = await evalApi.runs({ page: p, size: PAGE_SIZE });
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
      const data = await evalApi.traces({ page: p, size: PAGE_SIZE });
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
    void loadGroups();
  }, []);

  useEffect(() => {
    if (tab === 'cases') void loadCases(1);
    if (tab === 'runs') {
      void loadPlans();
      void loadRuns(1);
    }
    if (tab === 'dashboard') {
      void loadCases(1);
      void loadRuns(1);
    }
    if (tab === 'traces') void loadTraces(1);
    if (tab === 'viz') void loadVizRuns();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, groupName]);

  // 选中 run 变化时拉取指标
  useEffect(() => {
    if (vizRunId) void loadViz(vizRunId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vizRunId]);

  const openCreateCase = () => {
    setEditingCase(null);
    caseForm.resetFields();
    caseForm.setFieldsValue({ enabled: true, groupName: groupName || undefined });
    setCaseModal(true);
  };

  const openEditCase = (record: EvalCase) => {
    setEditingCase(record);
    caseForm.setFieldsValue({ ...record, enabled: !!record.enabled });
    setCaseModal(true);
  };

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
      void loadCases(casePage);
    } catch {
      // 校验或请求失败
    } finally {
      setCaseSubmitting(false);
    }
  };

  const toggleCase = async (record: EvalCase, enabled: boolean) => {
    await evalApi.updateCase(record.id, { enabled: enabled ? 1 : 0 });
    void loadCases(casePage);
  };

  const removeCase = async (record: EvalCase) => {
    await evalApi.deleteCase(record.id);
    message.success('已删除');
    void loadCases(casePage);
  };

  const openCreatePlan = () => {
    setEditingPlan(null);
    planForm.resetFields();
    setPlanModal(true);
  };

  const openEditPlan = (record: EvalPlan) => {
    setEditingPlan(record);
    planForm.setFieldsValue({ ...record });
    setPlanModal(true);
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
      void loadPlans();
    } catch {
      // 校验或请求失败
    } finally {
      setPlanSubmitting(false);
    }
  };

  const removePlan = async (record: EvalPlan) => {
    await evalApi.deletePlan(record.id);
    void loadPlans();
  };

  const openCreateRun = () => {
    runForm.resetFields();
    runForm.setFieldsValue({ mode: 'fast' });
    setRunModal(true);
  };

  const submitRun = async () => {
    const values = await runForm.validateFields();
    setRunSubmitting(true);
    try {
      await evalApi.createRun(values as unknown as Record<string, unknown>);
      message.success('评测批次已创建');
      setRunModal(false);
      void loadRuns(1);
    } catch {
      // 校验或请求失败
    } finally {
      setRunSubmitting(false);
    }
  };

  const removeRun = async (record: EvalRun) => {
    await evalApi.deleteRun(record.id);
    message.success('已删除');
    void loadRuns(runPage);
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

  const openScore = (record: EvalTrace) => {
    setScoring(record);
    setScoreValue(record.score ?? 60);
    setScoreModal(true);
  };

  const submitScore = async () => {
    if (!scoring) return;
    await evalApi.score(scoring.id, { score: scoreValue });
    message.success('评分已保存');
    setScoreModal(false);
    void loadTraces(tracePage);
  };

  const promote = async (record: EvalTrace) => {
    // TODO: 后端 promote 入参字段未明确，这里按 traceId 提交，联调时按实际契约调整
    await evalApi.promote({ traceId: record.id });
    message.success('已沉淀为用例');
  };

  const avgPassRate = runs.length
    ? Math.round(runs.reduce((sum, run) => sum + (run.passRate ?? 0), 0) / runs.length)
    : 0;

  return {
    // 分栏
    tab,
    setTab,
    // 分组
    groups,
    groupName,
    setGroupName,
    // 用例
    cases,
    caseTotal,
    casePage,
    caseLoading,
    caseModal,
    setCaseModal,
    caseSubmitting,
    editingCase,
    caseForm,
    loadCases,
    openCreateCase,
    openEditCase,
    submitCase,
    toggleCase,
    removeCase,
    // 方案
    plans,
    planModal,
    setPlanModal,
    planSubmitting,
    editingPlan,
    planForm,
    loadPlans,
    openCreatePlan,
    openEditPlan,
    submitPlan,
    removePlan,
    // 执行批次
    runs,
    runTotal,
    runPage,
    runLoading,
    runModal,
    setRunModal,
    runSubmitting,
    runForm,
    loadRuns,
    openCreateRun,
    submitRun,
    removeRun,
    // 仪表盘
    quickQuestion,
    setQuickQuestion,
    quicking,
    quickResult,
    quickEval,
    // 轨迹
    traces,
    traceTotal,
    tracePage,
    traceLoading,
    scoreModal,
    setScoreModal,
    scoreValue,
    setScoreValue,
    scoring,
    loadTraces,
    openScore,
    submitScore,
    promote,
    // 指标看板
    vizRuns,
    vizRunId,
    setVizRunId,
    vizData,
    vizLoading,
    loadViz,
    loadVizRuns,
    // 汇总
    avgPassRate,
  };
}

/** 评测中心 hook 的返回类型，供子区块与弹窗共享 */
export type EvalCenterModel = ReturnType<typeof useEvalCenter>;
