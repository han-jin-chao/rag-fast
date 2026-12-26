import { useCallback, useEffect, useRef, useState } from 'react';
import { message } from 'antd';
import { skillRunStream, skillsApi, type SkillItem } from '../../../api/skills';

/**
 * 技能中心控制器：技能目录、详情、启停、热加载与在线运行。
 * 桌面页（SkillsPage）与移动页（SkillsMobile）共用，逻辑与原 Skills.tsx 一致。
 */
export function useSkills() {
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [errors, setErrors] = useState<Array<{ path: string; error: string }>>([]);
  const [loading, setLoading] = useState(false);

  // 详情抽屉
  const [detail, setDetail] = useState<SkillItem | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);

  // 在线运行
  const [runSkill, setRunSkill] = useState<SkillItem | null>(null);
  const [runInputs, setRunInputs] = useState<Record<string, string>>({});
  const [runReport, setRunReport] = useState('');
  const [running, setRunning] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await skillsApi.list();
      setSkills(res.items || []);
      setErrors(res.errors || []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  /** 热加载技能清单（仅管理员） */
  const handleReload = async () => {
    const res = await skillsApi.reload();
    message.success(`已热加载 ${res.total} 个技能，其中启用 ${res.active} 个`);
    await load();
  };

  /** 启用 / 停用技能（仅管理员） */
  const handleToggle = async (skill: SkillItem) => {
    const next = skill.status === 'active' ? 'disabled' : 'active';
    await skillsApi.setStatus(skill.id, next);
    message.success(next === 'active' ? '已启用' : '已停用');
    await load();
  };

  /** 打开详情抽屉：按需拉取完整技能定义 */
  const openDetail = async (skill: SkillItem) => {
    const data = await skillsApi.detail(skill.id);
    setDetail(data);
    setDetailOpen(true);
  };

  const closeDetail = () => setDetailOpen(false);

  /** 打开运行弹窗：按输入契约初始化空值 */
  const openRun = (skill: SkillItem) => {
    const initial: Record<string, string> = {};
    (skill.inputs || []).forEach((spec) => {
      initial[spec.name] = '';
    });
    setRunInputs(initial);
    setRunReport('');
    setConfirmed(false);
    setRunSkill(skill);
  };

  const closeRun = () => {
    abortRef.current?.abort();
    setRunSkill(null);
  };

  const handleRun = async () => {
    if (!runSkill || running) return;
    for (const spec of runSkill.inputs || []) {
      if (spec.required && !(runInputs[spec.name] || '').trim()) {
        message.warning(`请填写：${spec.label || spec.description || spec.name}`);
        return;
      }
    }
    if (runSkill.human_review?.required && !confirmed) {
      message.warning('请先勾选人工确认，再运行该高风险技能');
      return;
    }
    setRunning(true);
    setRunReport('');
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await skillRunStream(
        runSkill.id,
        runInputs,
        (evt) => {
          if (evt.type === 'delta' && evt.content) {
            setRunReport((prev) => prev + evt.content);
          } else if (evt.type === 'error') {
            message.error(evt.message || '技能执行失败');
          }
        },
        controller.signal,
        confirmed,
      );
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        message.error((e as Error).message || '技能执行失败');
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const stopRun = () => abortRef.current?.abort();

  const setRunInput = (name: string, value: string) =>
    setRunInputs((prev) => ({ ...prev, [name]: value }));

  return {
    skills,
    errors,
    loading,
    detail,
    detailOpen,
    runSkill,
    runInputs,
    runReport,
    running,
    confirmed,
    setConfirmed,
    load,
    reload: handleReload,
    toggle: handleToggle,
    openDetail,
    closeDetail,
    openRun,
    closeRun,
    run: handleRun,
    stopRun,
    setRunInput,
  };
}

/** useSkills 的返回类型，供展示型子组件声明 props */
export type SkillsController = ReturnType<typeof useSkills>;
