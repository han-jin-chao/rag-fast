import { dwApi } from '../../../api';
import { formatNumber } from '../../../lib/format';
import { StatCard } from '../../../components/ui';
import styles from './DataPlatformOverview.module.css';

/**
 * 数据中台概览计数。
 * 后端 /api/dw/overview 返回 Map<String, Object>，api 层未建模，
 * 这里只声明页面用到的 5 个计数字段，做窄化视图。
 */
export interface DwOverview {
  /** 指标总数 */
  metricCount: number;
  /** 埋点事件总数 */
  eventCount: number;
  /** 今日埋点事件数 */
  todayEventCount: number;
  /** 日报明细条数 */
  dailyCount: number;
  /** 报表数 */
  reportCount: number;
}

/** 拉取概览计数：字段缺失或非数值时按 0 处理，避免展示 NaN */
export async function loadDwOverview(): Promise<DwOverview> {
  const raw = await dwApi.overview();
  const num = (value: unknown): number =>
    typeof value === 'number' && Number.isFinite(value) ? value : 0;
  return {
    metricCount: num(raw.metricCount),
    eventCount: num(raw.eventCount),
    todayEventCount: num(raw.todayEventCount),
    dailyCount: num(raw.dailyCount),
    reportCount: num(raw.reportCount),
  };
}

interface DataPlatformOverviewProps {
  /** 概览计数，首次加载前为 null */
  data: DwOverview | null;
  /** 首次加载态，仅用于骨架屏 */
  loading?: boolean;
}

/** 数据中台 KPI 概览：指标 / 埋点 / 日报 / 报表四个口径的存量计数（桌面与移动共用） */
export default function DataPlatformOverview({ data, loading = false }: DataPlatformOverviewProps) {
  const skeleton = loading && !data;

  return (
    <div className={styles.statGrid}>
      <StatCard
        label="指标总数"
        value={formatNumber(data?.metricCount ?? 0)}
        loading={skeleton}
        footer="已定义的指标口径数量"
      />
      <StatCard
        label="埋点事件"
        value={formatNumber(data?.eventCount ?? 0)}
        loading={skeleton}
        footer="累计上报的事件条数"
      />
      <StatCard
        label="今日事件"
        value={formatNumber(data?.todayEventCount ?? 0)}
        loading={skeleton}
        footer="按自然日统计"
      />
      <StatCard
        label="日报数据"
        value={formatNumber(data?.dailyCount ?? 0)}
        loading={skeleton}
        footer="聚合后的日报明细条数"
      />
      <StatCard
        label="报表数"
        value={formatNumber(data?.reportCount ?? 0)}
        loading={skeleton}
        footer="已保存的可视化报表"
      />
    </div>
  );
}
