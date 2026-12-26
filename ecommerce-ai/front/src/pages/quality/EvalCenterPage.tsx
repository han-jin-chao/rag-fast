import { Space, Tabs } from 'antd';
import { DashboardOutlined } from '@ant-design/icons';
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
import styles from './EvalCenterPage.module.css';

/** 评测中心（桌面端）：用例集 / 方案与执行 / 质量仪表盘 / 轨迹复盘 / 指标看板 */
export default function EvalCenterPage() {
  const model = useEvalCenter();

  const tabItems = [
    { key: 'cases', label: '用例集', children: <CasesSection model={model} /> },
    {
      key: 'runs',
      label: '方案与执行',
      children: (
        <div className={styles.stack}>
          <PlansSection model={model} />
          <RunsSection model={model} />
        </div>
      ),
    },
    { key: 'dashboard', label: '质量仪表盘', children: <DashboardSection model={model} /> },
    { key: 'traces', label: '轨迹复盘', children: <TracesSection model={model} /> },
    {
      key: 'viz',
      label: (
        <Space>
          <DashboardOutlined />
          指标看板
        </Space>
      ),
      children: <VizSection model={model} />,
    },
  ];

  return (
    <PageContainer
      title="评测中心"
      description="管理评测用例、方案与执行批次，复盘评测轨迹并查看指标看板"
    >
      <Tabs
        activeKey={model.tab}
        onChange={(key) => model.setTab(key as EvalTab)}
        items={tabItems}
      />

      <CaseModal model={model} />
      <PlanModal model={model} />
      <RunModal model={model} />
      <ScoreModal model={model} />
    </PageContainer>
  );
}
