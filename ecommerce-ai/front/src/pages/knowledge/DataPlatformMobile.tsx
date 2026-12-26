import { Tabs } from 'antd';
import { PageContainer } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import DataPlatformOverview, { loadDwOverview } from './components/DataPlatformOverview';
import type { DwOverview } from './components/DataPlatformOverview';
import ExportSection from './components/ExportSection';
import MetricSection from './components/MetricSection';
import ReportSection from './components/ReportSection';
import TrackDailySection from './components/TrackDailySection';
import styles from './DataPlatformMobile.module.css';

/**
 * 数据中台（移动端）。
 * 与桌面端共用同一批子区块（表格自动降级为卡片），差异只在：
 * 标签文案缩短避免标签栏溢出、触控目标抬高到 44px、图表单列。
 */
export default function DataPlatformMobile() {
  const { data: overview, loading: overviewLoading, reload: reloadOverview } =
    useAsync<DwOverview>(loadDwOverview);

  return (
    <PageContainer title="数据中台" description="查看指标口径与日报，构建报表并导出。">
      <div className={styles.page}>
        <DataPlatformOverview data={overview} loading={overviewLoading} />
        <Tabs
          className={styles.tabs}
          size="small"
          items={[
            {
              key: 'metric',
              label: '指标',
              children: <MetricSection onChanged={reloadOverview} />,
            },
            {
              key: 'event',
              label: '埋点',
              children: <TrackDailySection onChanged={reloadOverview} />,
            },
            {
              key: 'report',
              label: '报表',
              children: <ReportSection onChanged={reloadOverview} />,
            },
            {
              key: 'export',
              label: '导出',
              children: <ExportSection />,
            },
          ]}
        />
      </div>
    </PageContainer>
  );
}
