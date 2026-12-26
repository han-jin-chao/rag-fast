import { useCallback, useEffect, useState } from 'react';
import { message } from 'antd';
import { deviceApi } from '../../../api/device';
import type {
  DeviceChannel,
  DeviceProtocol,
  DeviceTestPlan,
  DeviceTestRun,
} from '../../../api/device';
import { ResponsiveTabs } from './common';
import PlanPane from './PlanPane';
import RunPane from './RunPane';

interface TestPlanTabProps {
  /** 运行完成后引导前往「④ 报文分析」 */
  onNext?: () => void;
}

/** Tab3：测试方案与执行（方案面板 + 执行与运行记录面板） */
export default function TestPlanTab({ onNext }: TestPlanTabProps) {
  const [plans, setPlans] = useState<DeviceTestPlan[]>([]);
  const [runs, setRuns] = useState<DeviceTestRun[]>([]);
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [channels, setChannels] = useState<DeviceChannel[]>([]);
  const [loading, setLoading] = useState(false);

  // 子页签：测试方案 / 执行与运行记录
  const [activeKey, setActiveKey] = useState('plan');

  // 执行区（方案面板「选中并前往执行」需要写入，故提升到本层）
  const [selectedPlanId, setSelectedPlanId] = useState<number | undefined>(undefined);
  const [runChannelId, setRunChannelId] = useState<number | undefined>(undefined);
  const [repeat, setRepeat] = useState(1);
  const [repeatInterval, setRepeatInterval] = useState(0);
  const [running, setRunning] = useState(false);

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

  const reloadRuns = useCallback(async () => {
    try {
      setRuns(await deviceApi.runs(undefined, 20));
    } catch {
      /* 提示已统一 */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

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

  /** 方案面板「选中并前往执行」 */
  const goRun = (plan: DeviceTestPlan) => {
    setSelectedPlanId(plan.id);
    setRunChannelId(plan.channelId);
    setActiveKey('run');
    message.info(`已在执行区选中方案「${plan.name}」`);
  };

  return (
    <ResponsiveTabs
      activeKey={activeKey}
      onChange={setActiveKey}
      items={[
        {
          key: 'plan',
          label: '测试方案',
          children: (
            <PlanPane
              plans={plans}
              protocols={protocols}
              channels={channels}
              loading={loading}
              onReload={load}
              onRunPlan={goRun}
            />
          ),
        },
        {
          key: 'run',
          label: '执行与运行记录',
          children: (
            <RunPane
              plans={plans}
              channels={channels}
              runs={runs}
              loading={loading}
              selectedPlanId={selectedPlanId}
              runChannelId={runChannelId}
              repeat={repeat}
              repeatInterval={repeatInterval}
              running={running}
              onSelectPlan={handleSelectPlan}
              onChannelChange={setRunChannelId}
              onRepeatChange={setRepeat}
              onIntervalChange={setRepeatInterval}
              onRun={handleRun}
              onReloadRuns={reloadRuns}
              onNext={onNext}
            />
          ),
        },
      ]}
    />
  );
}
