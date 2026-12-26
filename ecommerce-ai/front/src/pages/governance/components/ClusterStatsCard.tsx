import { EmptyState, StatCard } from '../../../components/ui';
import { toStatsView } from './clusterMeta';
import styles from './clusterForm.module.css';

interface ClusterStatsCardProps {
  /** 后端原始统计 Record */
  stats: Record<string, unknown> | null;
  /** 加载中 */
  loading: boolean;
}

/** 集群统计：节点总数 / UP / DOWN / 近1小时调用 / 成功率 / 路由数 */
export default function ClusterStatsCard({ stats, loading }: ClusterStatsCardProps) {
  if (!stats && !loading) {
    return <EmptyState title="暂无统计数据" description="集群尚未上报统计指标" />;
  }

  const view = toStatsView(stats);
  const items = [
    { key: 'totalNodes', label: '节点总数', value: view.totalNodes },
    { key: 'upNodes', label: 'UP', value: view.upNodes },
    { key: 'downNodes', label: 'DOWN', value: view.downNodes },
    { key: 'hourCalls', label: '近1小时调用', value: view.hourCalls },
    { key: 'successRate', label: '成功率', value: view.successRate },
    { key: 'routeCount', label: '路由数', value: view.routeCount },
  ];

  return (
    <div className={styles.statsGrid}>
      {items.map((item) => (
        <StatCard key={item.key} label={item.label} value={item.value ?? '-'} loading={loading} />
      ))}
    </div>
  );
}
