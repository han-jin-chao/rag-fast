import { useEffect, useState } from 'react';
import { Form, message } from 'antd';
import { assessApi } from '../../../api';
import type {
  AssessCommission,
  AssessPeriod,
  AssessRule,
  AssessTarget,
  PageData,
} from '../../../api/types';
import { useAsync } from '../../../lib/useAsync';
import { PERIOD_PAGE_SIZE, TARGET_PAGE_SIZE, pickNumber } from './assessMeta';

/** 考核周期表单值 */
export type PeriodForm = {
  id?: number;
  name: string;
  startDate: string;
  endDate: string;
  status?: string;
};

/** 目标表单值 */
export type TargetForm = {
  userId: number;
  metricCode: string;
  metricName?: string;
  targetValue: number;
  weight?: number;
  unit?: string;
};

/** 评分表单值 */
export type ScoreForm = {
  userId: number;
  dimension: string;
  score: number;
  weight?: number;
};

/** 考核规则表单值 */
export type RuleForm = {
  name: string;
  metricCode: string;
  ruleType?: string;
  weightScore?: number;
  configJson?: string;
  redLine?: boolean;
  enabled?: boolean;
};

/** 周期列表查询条件：对象换新即触发重新请求 */
interface PeriodQuery {
  page: number;
}

/**
 * 销售考核控制器：考核周期 / 目标与评分 / 考核规则 / 提成核算 的状态与动作集中于此，
 * 桌面端（SalesAssessPage）与移动端（SalesAssessMobile）共用同一份实现，避免逻辑漂移。
 */
export function useAssessController() {
  // ---------- 考核周期 ----------
  const [periodQuery, setPeriodQuery] = useState<PeriodQuery>({ page: 1 });
  const [periodModal, setPeriodModal] = useState(false);
  const [editingPeriod, setEditingPeriod] = useState<AssessPeriod | null>(null);
  const [periodForm] = Form.useForm<PeriodForm>();

  const periodList = useAsync<PageData<AssessPeriod>>(
    () => assessApi.periods({ page: periodQuery.page, size: PERIOD_PAGE_SIZE }),
    [periodQuery],
  );

  // ---------- 目标与评分 ----------
  const [curPeriodId, setCurPeriodId] = useState<number | null>(null);
  const [targetModal, setTargetModal] = useState(false);
  const [scoreModal, setScoreModal] = useState(false);
  const [targetForm] = Form.useForm<TargetForm>();
  const [scoreForm] = Form.useForm<ScoreForm>();

  const targetList = useAsync<PageData<AssessTarget> | null>(
    () =>
      curPeriodId === null
        ? Promise.resolve(null)
        : assessApi.targets({ periodId: curPeriodId, page: 1, size: TARGET_PAGE_SIZE }),
    [curPeriodId],
  );

  const summaryQuery = useAsync<Record<string, unknown> | null>(
    () => (curPeriodId === null ? Promise.resolve(null) : assessApi.scoreSummary(curPeriodId)),
    [curPeriodId],
  );

  // ---------- 考核规则 ----------
  const [ruleModal, setRuleModal] = useState(false);
  const [editingRule, setEditingRule] = useState<AssessRule | null>(null);
  const [ruleForm] = Form.useForm<RuleForm>();
  const ruleList = useAsync<AssessRule[]>(() => assessApi.rules(), []);

  // ---------- 提成核算 ----------
  const [commissionPeriodId, setCommissionPeriodId] = useState<number | null>(null);
  const [commissionUserId, setCommissionUserId] = useState<number | null>(null);
  const [commissionBase, setCommissionBase] = useState(0);
  const [commissionRows, setCommissionRows] = useState<AssessCommission[]>([]);
  const [commissionLoading, setCommissionLoading] = useState(false);

  const periods = periodList.data?.records ?? [];
  const targets = targetList.data?.records ?? [];
  const rules = ruleList.data ?? [];

  // 首个周期自动选中（与旧版一致：curPeriodId 为空时取第一条）
  useEffect(() => {
    const first = periodList.data?.records[0];
    if (curPeriodId === null && first) {
      setCurPeriodId(first.id);
    }
  }, [curPeriodId, periodList.data]);

  // ---------- 考核周期 ----------
  const openPeriodCreate = () => {
    setEditingPeriod(null);
    periodForm.resetFields();
    periodForm.setFieldsValue({ status: 'ACTIVE' });
    setPeriodModal(true);
  };

  const openPeriodEdit = (row: AssessPeriod) => {
    setEditingPeriod(row);
    periodForm.setFieldsValue({
      id: row.id,
      name: row.name,
      startDate: row.startDate,
      endDate: row.endDate,
      status: row.status,
    });
    setPeriodModal(true);
  };

  const submitPeriod = async () => {
    const values = await periodForm.validateFields();
    const payload: Record<string, unknown> = { ...values };
    try {
      if (editingPeriod) {
        await assessApi.updatePeriod(editingPeriod.id, payload);
        message.success('已更新考核周期');
      } else {
        await assessApi.createPeriod(payload);
        message.success('已创建考核周期');
      }
      setPeriodModal(false);
      periodList.reload();
    } catch {
      // 校验或请求失败
    }
  };

  const removePeriod = async (row: AssessPeriod) => {
    try {
      await assessApi.removePeriod(row.id);
      message.success('已删除考核周期');
      periodList.reload();
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- 目标与评分 ----------
  const openTargetCreate = () => {
    targetForm.resetFields();
    setTargetModal(true);
  };

  const submitTarget = async () => {
    if (curPeriodId === null) {
      message.warning('请先选择考核周期');
      return;
    }
    const values = await targetForm.validateFields();
    try {
      const item: Record<string, unknown> = { ...values, periodId: curPeriodId };
      await assessApi.saveTargets({ periodId: curPeriodId, items: [item] });
      message.success('已新增目标');
      setTargetModal(false);
      targetList.reload();
    } catch {
      // 校验或请求失败
    }
  };

  const submitScore = async () => {
    if (curPeriodId === null) {
      message.warning('请先选择考核周期');
      return;
    }
    const values = await scoreForm.validateFields();
    try {
      const payload: Record<string, unknown> = { ...values, periodId: curPeriodId };
      await assessApi.saveScores([payload]);
      message.success('评分已录入');
      setScoreModal(false);
      summaryQuery.reload();
    } catch {
      // 校验或请求失败
    }
  };

  // ---------- 考核规则 ----------
  const openRuleCreate = () => {
    setEditingRule(null);
    ruleForm.resetFields();
    ruleForm.setFieldsValue({ redLine: false, enabled: true });
    setRuleModal(true);
  };

  const openRuleEdit = (row: AssessRule) => {
    setEditingRule(row);
    ruleForm.setFieldsValue({
      name: row.name,
      metricCode: row.metricCode,
      ruleType: row.ruleType,
      weightScore:
        pickNumber(row as Record<string, unknown>, ['weightScore', 'weight', 'score']) ?? undefined,
      configJson: row.configJson,
      redLine: Number(row.redLine) === 1,
      enabled: Number(row.enabled) === 1,
    });
    setRuleModal(true);
  };

  const submitRule = async () => {
    const values = await ruleForm.validateFields();
    const payload: Record<string, unknown> = {
      ...values,
      redLine: values.redLine ? 1 : 0,
      enabled: values.enabled ? 1 : 0,
    };
    try {
      if (editingRule) {
        await assessApi.updateRule(editingRule.id, payload);
        message.success('已更新规则');
      } else {
        await assessApi.createRule(payload);
        message.success('已创建规则');
      }
      setRuleModal(false);
      ruleList.reload();
    } catch {
      // 校验或请求失败
    }
  };

  const removeRule = async (row: AssessRule) => {
    try {
      await assessApi.removeRule(row.id);
      message.success('已删除规则');
      ruleList.reload();
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- 提成核算 ----------
  const runCommission = async () => {
    if (commissionPeriodId === null) {
      message.warning('请选择考核周期');
      return;
    }
    if (commissionUserId === null) {
      message.warning('请输入用户ID');
      return;
    }
    setCommissionLoading(true);
    try {
      const result = await assessApi.calcCommission({
        periodId: commissionPeriodId,
        userId: commissionUserId,
        baseAmount: commissionBase,
      });
      setCommissionRows([result]);
      message.success('核算完成');
    } catch {
      // 拦截器已提示
    } finally {
      setCommissionLoading(false);
    }
  };

  const periodOptions = periods.map((item) => ({ label: item.name, value: item.id }));

  return {
    // 考核周期
    periods,
    periodTotal: periodList.data?.total ?? 0,
    periodPage: periodQuery.page,
    periodLoading: periodList.loading,
    setPeriodPage: (page: number) => setPeriodQuery({ page }),
    periodModal,
    setPeriodModal,
    editingPeriod,
    periodForm,
    openPeriodCreate,
    openPeriodEdit,
    submitPeriod,
    removePeriod,
    // 目标与评分
    curPeriodId,
    setCurPeriodId,
    targets,
    targetLoading: targetList.loading,
    targetModal,
    setTargetModal,
    scoreModal,
    setScoreModal,
    summary: summaryQuery.data,
    targetForm,
    scoreForm,
    openTargetCreate,
    submitTarget,
    submitScore,
    // 考核规则
    rules,
    ruleLoading: ruleList.loading,
    ruleReload: ruleList.reload,
    ruleModal,
    setRuleModal,
    editingRule,
    ruleForm,
    openRuleCreate,
    openRuleEdit,
    submitRule,
    removeRule,
    // 提成核算
    commissionPeriodId,
    setCommissionPeriodId,
    commissionUserId,
    setCommissionUserId,
    commissionBase,
    setCommissionBase,
    commissionRows,
    commissionLoading,
    runCommission,
    // 公共
    periodOptions,
  };
}

export type AssessController = ReturnType<typeof useAssessController>;
