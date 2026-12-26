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
import type { EvalTabKey } from './useEvalCenterState';
import styles from './EvalCenterMobile.module.css';

/** 移动端页签：横向滚动的分段控件 */
const TABS: { key: EvalTabKey; label: string }[] = [
  { key: 'cases', label: '用例集' },
  { key: 'runs', label: '方案与执行' },
  { key: 'dashboard', label: '质量仪表盘' },
  { key: 'metrics', label: '指标看板' },
  { key: 'optimize', label: '优化中心' },
];

/**
 * 评测中心（移动端）：分段控件切换页签，表格降级为卡片列表，触控 ≥44px，无横向滚动。
 * 共享状态与桌面页共用 useEvalCenterState。
 */
export default function EvalCenterMobile() {
  const s = useEvalCenterState();

  return (
    <PageContainer
      title="评测中心"
      description="设计评测方案、一键执行评测、查看批次结果，并用指标趋势与自动优化持续改进质量。"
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

        <div className={styles.segmented} role="tablist">
          {TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={s.tabKey === tab.key}
              className={[styles.segment, s.tabKey === tab.key ? styles.segmentActive : '']
                .filter(Boolean)
                .join(' ')}
              onClick={() => s.setTabKey(tab.key)}
            >
              {tab.label}
              {tab.key === 'runs' && s.hasRunning ? <span className={styles.dot} /> : null}
            </button>
          ))}
        </div>

        <div className={styles.tabBody}>
          {s.tabKey === 'cases' && <EvalCasesSection />}
          {s.tabKey === 'runs' && (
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
          )}
          {s.tabKey === 'dashboard' && (
            <EvalDashboardSection dashboard={s.dashboard} loading={s.loading} latestRun={s.latestRun} />
          )}
          {s.tabKey === 'metrics' && <EvalMetricsSection />}
          {s.tabKey === 'optimize' && (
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
          )}
        </div>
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
