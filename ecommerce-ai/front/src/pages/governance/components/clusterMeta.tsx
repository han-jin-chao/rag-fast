/**
 * Agent 集群：桌面端与移动端共用的元数据。
 * 收敛表单类型、策略枚举、状态语义色、列定义与统计视图，避免两端各维护一份。
 */
import type { ColumnsType } from 'antd/es/table';
import type { ClusterNode, ClusterRoute } from '../../../api/types';
import { StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';

/** 节点表单 */
export interface NodeForm {
  nodeCode: string;
  nodeName?: string;
  agentRole?: string;
  endpoint?: string;
  version?: string;
  weight?: number;
}

/** 路由表单 */
export interface RouteForm {
  routeKey: string;
  strategy?: string;
  fallbackRole?: string;
}

/** 节点列表分页大小（与原页面一致） */
export const NODE_PAGE_SIZE = 10;

/** 负载均衡策略枚举 */
export const STRATEGY_OPTIONS = [
  { label: 'ROUND_ROBIN', value: 'ROUND_ROBIN' },
  { label: 'WEIGHTED_RANDOM', value: 'WEIGHTED_RANDOM' },
  { label: 'LEAST_USED', value: 'LEAST_USED' },
];

/** 节点健康状态 → 语义色 */
const NODE_STATUS_TONE: Record<string, StatusTone> = {
  UP: 'success',
  DOWN: 'error',
};

/** 节点健康状态 → 语义色 */
export function nodeStatusTone(status?: string): StatusTone {
  return status ? (NODE_STATUS_TONE[status] ?? 'neutral') : 'neutral';
}

/** 路由启用状态 → 语义色 */
export function routeEnabledTone(enabled?: number): StatusTone {
  return enabled === 1 ? 'success' : 'neutral';
}

/** 从 Record 中按候选 key 读取数字（容错后端字段命名差异） */
export function pickNum(source: Record<string, unknown>, keys: string[]): number | undefined {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'number') return value;
    if (typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value))) {
      return Number(value);
    }
  }
  return undefined;
}

/** 集群统计视图：把后端可能变化的字段名收敛为固定 6 项 */
export interface ClusterStatsView {
  totalNodes?: number;
  upNodes?: number;
  downNodes?: number;
  hourCalls?: number;
  successRate?: number;
  routeCount?: number;
}

/** 原始统计 Record → 固定 6 项视图 */
export function toStatsView(stats: Record<string, unknown> | null): ClusterStatsView {
  if (!stats) return {};
  return {
    totalNodes: pickNum(stats, ['totalNodes', 'nodeCount', 'total', 'count']),
    upNodes: pickNum(stats, ['up', 'upCount', 'upNodes']),
    downNodes: pickNum(stats, ['down', 'downCount', 'downNodes']),
    hourCalls: pickNum(stats, ['lastHourCalls', 'callsLastHour', 'hourCalls', 'last1hCalls']),
    successRate: pickNum(stats, ['successRate', 'successRatio']),
    routeCount: pickNum(stats, ['routeCount', 'routes', 'totalRoutes']),
  };
}

/** 节点基础列（不含操作列，各端自行追加） */
export const nodeColumns: ColumnsType<ClusterNode> = [
  { title: '节点编码', dataIndex: 'nodeCode', key: 'nodeCode', width: 140 },
  {
    title: '名称',
    dataIndex: 'nodeName',
    key: 'nodeName',
    width: 140,
    render: (v?: string) => v || '-',
  },
  {
    title: '角色',
    dataIndex: 'agentRole',
    key: 'agentRole',
    width: 130,
    render: (v?: string) => v || '-',
  },
  {
    title: '端点',
    dataIndex: 'endpoint',
    key: 'endpoint',
    ellipsis: true,
    render: (v?: string) => v || '-',
  },
  {
    title: '版本',
    dataIndex: 'version',
    key: 'version',
    width: 100,
    render: (v?: string) => v || '-',
  },
  {
    title: '权重',
    dataIndex: 'weight',
    key: 'weight',
    width: 90,
    render: (v?: number) => v ?? '-',
  },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    width: 110,
    render: (v?: string) => <StatusTag tone={nodeStatusTone(v)}>{v || '-'}</StatusTag>,
  },
  {
    title: '最后心跳',
    dataIndex: 'lastHeartbeat',
    key: 'lastHeartbeat',
    width: 170,
    render: (v?: string) => formatDateTime(v),
  },
];

/** 路由基础列（不含操作列） */
export const routeColumns: ColumnsType<ClusterRoute> = [
  { title: '路由标识', dataIndex: 'routeKey', key: 'routeKey', width: 160 },
  {
    title: '策略',
    dataIndex: 'strategy',
    key: 'strategy',
    width: 180,
    render: (v?: string) => v || '-',
  },
  {
    title: '回退角色',
    dataIndex: 'fallbackRole',
    key: 'fallbackRole',
    width: 140,
    render: (v?: string) => v || '-',
  },
  {
    title: '启用',
    dataIndex: 'enabled',
    key: 'enabled',
    width: 100,
    render: (v?: number) => (
      <StatusTag tone={routeEnabledTone(v)}>{v === 1 ? '启用' : '停用'}</StatusTag>
    ),
  },
];
