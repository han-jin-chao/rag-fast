import { Tabs } from 'antd';
import { PageContainer } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import DataPlatformOverview, { loadDwOverview } from './components/DataPlatformOverview';
import type { DwOverview } from './components/DataPlatformOverview';
import ExportSection from './components/ExportSection';
import MetricSection from './components/MetricSection';
import ReportSection from './components/ReportSection';
import TrackDailySection from './components/TrackDailySection';
import styles from './DataPlatformPage.module.css';

/**
 * 数据中台（桌面端）。
 * 四个区块（指标口径 / 埋点与日报 / 报表与可视化 / 导出记录）各自持有分页与加载状态，
 * 页面只负责 KPI 概览与标签页编排。
 */
export default function DataPlatformPage() {
  const { data: overview, loading: overviewLoading, reload: reloadOverview } =
    useAsync<DwOverview>(loadDwOverview);

  return (
    <PageContainer
      title="数据中台"
      description="定义指标口径、上报埋点事件、聚合每日指标，并把指标构建成可视化报表后导出。"
    >
      <div className={styles.page}>
        <DataPlatformOverview data={overview} loading={overviewLoading} />
        <Tabs
          className={styles.tabs}
          items={[
            {
              key: 'metric',
              label: '指标口径',
              children: <MetricSection onChanged={reloadOverview} />,
            },
            {
              key: 'event',
              label: '埋点与日报',
              children: <TrackDailySection onChanged={reloadOverview} />,
            },
            {
              key: 'report',
              label: '报表与可视化',
              children: <ReportSection onChanged={reloadOverview} />,
            },
            {
              key: 'export',
              label: '导出记录',
              children: <ExportSection />,
            },
          ]}
        />
      </div>
    </PageContainer>
  );
}
