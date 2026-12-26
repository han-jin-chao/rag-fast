import type { ReactNode } from 'react';
import {
  ApiOutlined,
  AppstoreOutlined,
  AuditOutlined,
  BarChartOutlined,
  ClusterOutlined,
  CommentOutlined,
  CustomerServiceOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  GoldOutlined,
  MonitorOutlined,
  NodeIndexOutlined,
  PictureOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  SettingOutlined,
  ShoppingOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  TrophyOutlined,
} from '@ant-design/icons';

/**
 * 导航配置：桌面侧边栏、移动端抽屉、页面标题的唯一事实源。
 * 新增页面时只改这里 + routes.tsx。
 */

export interface NavItem {
  path: string;
  label: string;
  icon: ReactNode;
  adminOnly?: boolean;
  mobileTab?: boolean;
}

export interface NavGroup {
  key: string;
  label: string;
  icon: ReactNode;
  children: NavItem[];
}

export const navGroups: NavGroup[] = [
  {
    key: 'overview',
    label: '总览',
    icon: <DashboardOutlined />,
    children: [{ path: '/dashboard', label: '仪表盘', icon: <DashboardOutlined />, mobileTab: true }],
  },
  {
    key: 'apps',
    label: '智能应用',
    icon: <AppstoreOutlined />,
    children: [
      { path: '/chat', label: '智能问答', icon: <CommentOutlined />, mobileTab: true },
      { path: '/customer-service', label: 'AI 客服', icon: <CustomerServiceOutlined /> },
      { path: '/catalog', label: '商品中心', icon: <ShoppingOutlined />, mobileTab: true },
    ],
  },
  {
    key: 'knowledge',
    label: '知识与数据',
    icon: <DatabaseOutlined />,
    children: [
      { path: '/kb', label: '知识库', icon: <DatabaseOutlined /> },
      // 检索与问答同属「提问拿答案」，这里定位是调试：看命中文段，不是第二个问答入口
      { path: '/search', label: '检索调试', icon: <SearchOutlined /> },
      // 三个素材入口按用途分开：素材 CRUD / 标签授权与 AI 生成，避免「素材库」「AI 素材管理」同名难辨
      { path: '/materials', label: '素材库', icon: <PictureOutlined />, mobileTab: true },
      { path: '/material-center', label: '素材标签与生成', icon: <RobotOutlined /> },
    ],
  },
  {
    key: 'agents',
    label: 'Agent 治理',
    icon: <ClusterOutlined />,
    children: [
      { path: '/agents', label: 'Agent 协作', icon: <RobotOutlined /> },
      { path: '/agent-cluster', label: 'Agent 集群', icon: <ClusterOutlined /> },
      { path: '/mcp-registry', label: 'MCP 注册中心', icon: <ApiOutlined /> },
    ],
  },
  {
    key: 'business',
    label: '经营分析',
    icon: <BarChartOutlined />,
    children: [
      { path: '/sales-assess', label: '销售考核', icon: <TrophyOutlined /> },
      { path: '/data-platform', label: '数据中台', icon: <BarChartOutlined /> },
    ],
  },
  {
    key: 'quality',
    label: '运营与质控',
    icon: <ExperimentOutlined />,
    children: [
      { path: '/eval-center', label: '评测中心', icon: <ExperimentOutlined />, adminOnly: true },
      { path: '/benchmark', label: '压测看板', icon: <ThunderboltOutlined />, adminOnly: true },
      { path: '/quality', label: '质量门禁', icon: <SafetyCertificateOutlined />, adminOnly: true },
      { path: '/trace', label: 'Agent 轨迹', icon: <NodeIndexOutlined />, adminOnly: true },
    ],
  },
  {
    key: 'platform',
    label: '平台',
    icon: <SettingOutlined />,
    children: [
      // 运维监控原本独占一个分组（只有 1 项），并入平台
      { path: '/ops', label: '运维监控', icon: <MonitorOutlined /> },
      { path: '/token', label: 'Token 中台', icon: <GoldOutlined />, adminOnly: true },
      { path: '/config', label: '配置中心', icon: <SettingOutlined />, adminOnly: true },
      { path: '/audit', label: '审核管理', icon: <AuditOutlined />, adminOnly: true },
      { path: '/users', label: '用户管理', icon: <TeamOutlined />, adminOnly: true },
    ],
  },
];

/** 展平后的全部导航项（按角色过滤） */
export function flattenNav(isAdmin: boolean): NavItem[] {
  return navGroups
    .flatMap((group) => group.children)
    .filter((item) => !item.adminOnly || isAdmin);
}

/** 移动端底部 tab：固定 4 项（3–5 项符合 Material / iOS 规范） */
export function mobileTabs(isAdmin: boolean): NavItem[] {
  return flattenNav(isAdmin)
    .filter((item) => item.mobileTab)
    .slice(0, 4);
}

/** 根据路径反查菜单文案，用于页面标题与文档标题 */
export function findNavLabel(path: string): string {
  for (const group of navGroups) {
    const hit = group.children.find((item) => item.path === path);
    if (hit) return hit.label;
  }
  return '';
}
