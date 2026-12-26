import { Badge, Space, Tabs } from 'antd';
import { DashboardOutlined, ExperimentOutlined } from '@ant-design/icons';
import { PageContainer } from '../../components/ui';
import EvalCenterHeader from './components/EvalCenterHeader';
import EvalCasesSection from './components/EvalCasesSection';
import EvalPlanSection from './components/EvalPlanSection';
import EvalRunsSection from './components/EvalRunsSection';
import EvalDashboardSection from './components/EvalDashboardSection';
import EvalMetricsSection from './components/EvalMetricsSection';
import EvalOptimizeSection from './components/EvalOptimizeSection';
import EvalRunReportModal from './components/EvalRunReportModal';
import { useEvalCenterState } from './useEvalCenterState';
import styles from './EvalCenterPage.module.css';

/**
 * 评测中心（桌面端）：Tab 编排 + 共享状态。
 *
 * 五个页签：用例集 / 方案设计与执行 / 质量仪表盘 / 指标看板 / 优化中心。
 * 共享状态（批次、优化看板、分组预设、一键评测）由 useEvalCenterState 提供，
 * 各页签内部状态下沉到对应子组件。
 */
export default function EvalCenterPage() {
  const s = useEvalCenterState();

  const tabItems = [
    {
      key: 'cases',
      label: (
        <Space>
          <ExperimentOutlined />
          用例集
        </Space>
      ),
      children: <EvalCasesSection />,
    },
    {
      key: 'runs',
      label: (
        <Space>
          <ExperimentOutlined />
          方案设计与执行
          {s.hasRunning ? <Badge status="processing" /> : null}
        </Space>
      ),
      children: (
        <div className={styles.tabStack}>
          <EvalPlanSection
            groups={s.groups}
            presets={s.presets}
            plans={s.plans}
            onReloadPlans={s.loadPlans}
            onRunCreated={() => s.loadRuns(1, s.runSize)}
          />
          <EvalRunsSection
            runs={s.runs}
            runsTotal={s.runsTotal}
            runsLoading={s.runsLoading}
            runPage={s.runPage}
            runSize={s.runSize}
            onPageChange={(page, size) => {
              s.setRunPage(page);
              s.setRunSize(size);
              void s.loadRuns(page, size);
            }}
            onRefresh={() => void s.loadRuns(s.runPage, s.runSize)}
            onDeleteRun={s.handleDeleteRun}
          />
        </div>
      ),
    },
    {
      key: 'dashboard',
      label: '质量仪表盘',
      children: (
        <EvalDashboardSection dashboard={s.dashboard} loading={s.loading} latestRun={s.latestRun} />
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
      children: <EvalMetricsSection />,
    },
    {
      key: 'optimize',
      label: '优化中心',
      children: (
        <EvalOptimizeSection
          dashboard={s.dashboard}
          rulesData={s.rulesData}
          loading={s.loading}
          autoEnabled={s.autoEnabled}
          autoMode={s.autoMode}
          onReload={s.load}
          onAutoChange={s.handleAutoChange}
          onModeChange={s.handleModeChange}
        />
      ),
    },
  ];

  return (
    <PageContainer
      title="评测中心"
      description="设计评测方案、一键执行评测、查看批次结果，并用 RAGAS 指标趋势与自动优化持续改进质量。"
    >
      <div className={styles.page}>
        <EvalCenterHeader
          caseTotal={s.caseTotal}
          plansCount={s.plans.length}
          runCount={s.runCount}
          passRate={s.passRate}
          avgScore={s.avgScore}
          autoEnabled={s.autoEnabled}
          autoMode={s.autoMode}
          groups={s.groups}
          quickGroup={s.quickGroup}
          onQuickGroupChange={s.setQuickGroup}
          quickLoading={s.quickLoading}
          onQuickRun={() => void s.handleQuickRun()}
          onRefresh={() => void s.handleRefresh()}
          loading={s.loading}
        />

        <Tabs activeKey={s.tabKey} onChange={(key) => s.setTabKey(key as typeof s.tabKey)} items={tabItems} />
      </div>

      <EvalRunReportModal
        runId={s.reportRunId}
        title="一键评测结果"
        onClose={() => void s.closeReport()}
        onViewReport={() => {
          s.setReportRunId(null);
          s.setTabKey('dashboard');
        }}
        viewReportLabel="查看质量仪表盘"
      />
    </PageContainer>
  );
}
