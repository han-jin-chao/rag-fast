/**
 * 评测中心共享状态 hook：桌面页与移动页共用同一份数据与处理器。
 *
 * 只承载「跨 Tab 共享」的状态（批次 / 优化看板 / 分组预设 / 一键评测），
 * 各 Tab 内部状态（用例筛选、方案表单、指标看板选批、优化建议）下沉到对应子组件。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { message } from 'antd';
import { evalApi, optimizeApi } from '../../api';
import type { EvalRun } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { asEvalDashboard, asEvalRulesData } from './evalShared';
import type { EvalDashboard, EvalRulesData } from './evalShared';

/** 评测中心页签 key */
export type EvalTabKey = 'cases' | 'runs' | 'dashboard' | 'metrics' | 'optimize';

export function useEvalCenterState() {
  // ---- 优化看板 / 规则 ----
  const [dashboard, setDashboard] = useState<EvalDashboard | null>(null);
  const [rulesData, setRulesData] = useState<EvalRulesData | null>(null);
  const [loading, setLoading] = useState(false);
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [autoMode, setAutoMode] = useState<'suggest' | 'apply'>('suggest');

  // ---- 评测批次 ----
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [runsTotal, setRunsTotal] = useState(0);
  const [runPage, setRunPage] = useState(1);
  const [runSize, setRunSize] = useState(10);
  const [runsLoading, setRunsLoading] = useState(false);

  // ---- 共享查询 ----
  const [groups, setGroups] = useState<string[]>([]);
  const { data: presetData } = useAsync(() => evalApi.groupPresets());
  const presets = presetData ?? [];
  const { data: plansData, reload: loadPlans } = useAsync(() => evalApi.plans());
  const plans = plansData ?? [];

  // ---- 页签 / 一键评测 ----
  const [tabKey, setTabKey] = useState<EvalTabKey>('cases');
  const [reportRunId, setReportRunId] = useState<number | null>(null);
  const [quickGroup, setQuickGroup] = useState<string | undefined>(undefined);
  const [quickLoading, setQuickLoading] = useState(false);

  /** 拉取优化看板与规则（含自动优化开关回填） */
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [dash, rules] = await Promise.all([optimizeApi.dashboard(50), optimizeApi.rules()]);
      const rulesView = asEvalRulesData(rules);
      setDashboard(asEvalDashboard(dash));
      setRulesData(rulesView);
      setAutoEnabled(Boolean(rulesView.autoOptimize));
      setAutoMode(rulesView.autoOptimizeMode === 'apply' ? 'apply' : 'suggest');
    } finally {
      setLoading(false);
    }
  }, []);

  /** 拉取评测批次（分页） */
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

  // 分组预设与方案库由 useAsync 在挂载时自动拉取（immediate 默认 true），
  // 这里不再重复调用其 reload，避免把「每次渲染新建」的 reload 放进依赖导致重复请求。
  useEffect(() => {
    void load();
    void loadRuns();
    evalApi
      .groups()
      .then((gs) => setGroups(gs ?? []))
      .catch(() => setGroups([]));
  }, [load, loadRuns]);

  // 有评测在跑时自动刷新批次状态
  const hasRunning = runs.some((r) => r.status === 'RUNNING');
  useEffect(() => {
    if (!hasRunning) return;
    const timer = setInterval(() => {
      void loadRuns(runPage, runSize);
    }, 3000);
    return () => clearInterval(timer);
  }, [hasRunning, runPage, runSize, loadRuns]);

  // ---- 派生数据 ----
  const latestRun = runs[0] ?? null;
  const latest = dashboard?.latest ?? null;
  const trend = dashboard?.trend ?? [];
  const radar = dashboard?.radar ?? [];
  const caseTotal = presets.reduce((sum, p) => sum + p.caseCount, 0);
  const runCount = Math.max(runsTotal, dashboard?.runCount ?? 0);

  /** 最新通过率（优先取最新后端批次，其次取看板 latest / 趋势最后一个点） */
  const passRate = useMemo(() => {
    const v = latestRun?.passRate ?? latest?.summary?.passRate ?? trend[trend.length - 1]?.passRate;
    return v == null ? null : Math.round(v * 100);
  }, [latestRun, latest, trend]);

  /** 最新平均分：优先取最新后端批次的 ROUGE-L，其次取雷达各指标 avg 的均值 */
  const avgScore = useMemo(() => {
    if (latestRun?.avgRouge != null) return Math.round(latestRun.avgRouge * 100);
    const vals = radar.map((r) => r.avg).filter((v): v is number => v != null);
    if (vals.length === 0) return null;
    return Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 100);
  }, [latestRun, radar]);

  // ---- 一键评测：默认参数直接发起，结果在弹窗中轮询展示 ----
  const handleQuickRun = useCallback(async () => {
    if (caseTotal === 0) {
      message.warning('暂无启用的评测用例，请先在用例集中创建或从对话沉淀');
      return;
    }
    setQuickLoading(true);
    try {
      const run = await evalApi.quickRun(quickGroup);
      setReportRunId(run.id);
      await loadRuns(1, runSize);
      await load();
    } finally {
      setQuickLoading(false);
    }
  }, [caseTotal, quickGroup, runSize, loadRuns, load]);

  /** 删除评测批次 */
  const handleDeleteRun = useCallback(
    async (id: number) => {
      await evalApi.deleteRun(id);
      message.success('已删除评测批次');
      await loadRuns(runPage, runSize);
      await load();
    },
    [runPage, runSize, loadRuns, load],
  );

  /** 刷新看板与批次 */
  const handleRefresh = useCallback(async () => {
    await load();
    await loadRuns(runPage, runSize);
  }, [load, loadRuns, runPage, runSize]);

  /** 关闭一键评测结果弹窗并回刷数据 */
  const closeReport = useCallback(async () => {
    setReportRunId(null);
    await loadRuns(runPage, runSize);
    await load();
  }, [loadRuns, runPage, runSize, load]);

  /** 切换自动优化开关 */
  const handleAutoChange = useCallback(
    async (checked: boolean) => {
      setAutoEnabled(checked);
      try {
        await optimizeApi.auto(checked, autoMode);
        message.success(checked ? '已开启自动优化' : '已关闭自动优化');
      } catch {
        setAutoEnabled(!checked);
      }
    },
    [autoMode],
  );

  /** 切换自动优化模式 */
  const handleModeChange = useCallback(
    async (mode: 'suggest' | 'apply') => {
      setAutoMode(mode);
      try {
        await optimizeApi.auto(autoEnabled, mode);
      } catch {
        setAutoMode(mode === 'apply' ? 'suggest' : 'apply');
      }
    },
    [autoEnabled],
  );

  return {
    // 优化看板 / 规则
    dashboard,
    rulesData,
    loading,
    autoEnabled,
    autoMode,
    load,
    // 批次
    runs,
    runsTotal,
    runPage,
    runSize,
    runsLoading,
    setRunPage,
    setRunSize,
    loadRuns,
    handleDeleteRun,
    // 共享查询
    groups,
    presets,
    plans,
    loadPlans,
    // 页签 / 一键评测
    tabKey,
    setTabKey,
    reportRunId,
    setReportRunId,
    quickGroup,
    setQuickGroup,
    quickLoading,
    handleQuickRun,
    closeReport,
    handleRefresh,
    // 自动优化
    handleAutoChange,
    handleModeChange,
    // 派生
    latestRun,
    caseTotal,
    runCount,
    passRate,
    avgScore,
    hasRunning,
  };
}

/** 共享状态类型：子组件 props 复用，避免手写一长串 */
export type EvalCenterState = ReturnType<typeof useEvalCenterState>;
