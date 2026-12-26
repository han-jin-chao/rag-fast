import { Segmented } from 'antd';
import { PageContainer } from '../../components/ui';
import { useEvalCenter } from './components/useEvalCenter';
import type { EvalTab } from './components/useEvalCenter';
import CasesSection from './components/CasesSection';
import PlansSection from './components/PlansSection';
import RunsSection from './components/RunsSection';
import DashboardSection from './components/DashboardSection';
import TracesSection from './components/TracesSection';
import VizSection from './components/VizSection';
import CaseModal from './components/CaseModal';
import PlanModal from './components/PlanModal';
import RunModal from './components/RunModal';
import ScoreModal from './components/ScoreModal';
import styles from './EvalCenterMobile.module.css';

const SEGMENTS: { label: string; value: EvalTab }[] = [
  { label: '用例', value: 'cases' },
  { label: '方案', value: 'runs' },
  { label: '仪表盘', value: 'dashboard' },
  { label: '轨迹', value: 'traces' },
  { label: '看板', value: 'viz' },
];

/** 评测中心（移动端）：分段控件切分栏，列表降级为卡片，触控目标 ≥44px */
export default function EvalCenterMobile() {
  const model = useEvalCenter();

  return (
    <PageContainer
      title="评测中心"
      description="管理评测用例、方案与执行批次，复盘评测轨迹并查看指标看板"
    >
      <div className={styles.page}>
        <Segmented
          className={styles.segmented}
          block
          value={model.tab}
          onChange={(value) => model.setTab(value as EvalTab)}
          options={SEGMENTS}
        />

        {model.tab === 'cases' ? <CasesSection model={model} /> : null}
        {model.tab === 'runs' ? (
          <div className={styles.stack}>
            <PlansSection model={model} />
            <RunsSection model={model} />
          </div>
        ) : null}
        {model.tab === 'dashboard' ? <DashboardSection model={model} /> : null}
        {model.tab === 'traces' ? <TracesSection model={model} /> : null}
        {model.tab === 'viz' ? <VizSection model={model} /> : null}
      </div>

      <CaseModal model={model} />
      <PlanModal model={model} />
      <RunModal model={model} />
      <ScoreModal model={model} />
    </PageContainer>
  );
}
