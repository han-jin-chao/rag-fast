import type { ReactNode } from 'react';
import {
  AppstoreOutlined,
  AuditOutlined,
  CloudOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  GoldOutlined,
  HistoryOutlined,
  InteractionOutlined,
  MonitorOutlined,
  NodeIndexOutlined,
  ReadOutlined,
  RocketOutlined,
  SafetyCertificateOutlined,
  SafetyOutlined,
  ScanOutlined,
  SearchOutlined,
  SettingOutlined,
  SyncOutlined,
  TeamOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';

/**
 * 导航配置：桌面侧边栏、移动端抽屉、页面标题的唯一事实源。
 * 新增页面时只改这里 + routes.tsx，不要在三处各写一份菜单。
 */

export interface NavItem {
  /** 路由路径，同时作为菜单 key */
  path: string;
  /** 菜单文案 */
  label: string;
  /** 图标 */
  icon: ReactNode;
  /** 仅管理员可见 */
  adminOnly?: boolean;
  /** 移动端底部 tab 是否展示 */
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
    children: [
      {
        path: '/dashboard',
        label: '仪表盘',
        icon: <DashboardOutlined />,
        mobileTab: true,
      },
    ],
  },
  {
    key: 'apps',
    label: '智能应用',
    icon: <AppstoreOutlined />,
    children: [
      { path: '/chat', label: '智能问答', icon: <CommentOutlined />, mobileTab: true },
      { path: '/bid-review', label: '投标合规审核', icon: <SafetyCertificateOutlined /> },
      { path: '/agents', label: '多 Agent 协作', icon: <TeamOutlined /> },
      { path: '/skills', label: '技能中心', icon: <ReadOutlined /> },
      { path: '/device', label: '设备通讯工作台', icon: <InteractionOutlined /> },
      { path: '/integrations', label: 'SaaS 集成', icon: <CloudOutlined /> },
    ],
  },
  {
    key: 'knowledge',
    label: '知识与数据',
    icon: <DatabaseOutlined />,
    children: [
      { path: '/kb', label: '知识库', icon: <DatabaseOutlined />, mobileTab: true },
      // 检索与问答同属「提问拿答案」，但这里定位是调试：看命中文段与重排分，不是第二个问答入口
      { path: '/search', label: '检索调试', icon: <SearchOutlined /> },
      { path: '/version', label: '索引版本', icon: <HistoryOutlined />, adminOnly: true },
    ],
  },
  {
    key: 'eval',
    label: '评测与质控',
    icon: <ExperimentOutlined />,
    children: [
      { path: '/eval-dashboard', label: '评测中心', icon: <DashboardOutlined />, adminOnly: true },
      { path: '/harness', label: '评测 Harness', icon: <RocketOutlined />, adminOnly: true },
      { path: '/quality', label: '质量门禁', icon: <SafetyCertificateOutlined />, adminOnly: true },
    ],
  },
  {
    // 越权 / 循环 / RAG 质检都是「防线配置 + 诊断」，与评测看板不是一类，单独成组
    key: 'guard',
    label: 'RAG 治理',
    icon: <SafetyCertificateOutlined />,
    children: [
      { path: '/guard', label: '越权防护', icon: <SafetyOutlined />, adminOnly: true },
      { path: '/loop-guard', label: '循环防护', icon: <SyncOutlined />, adminOnly: true },
      { path: '/rag-guard', label: 'RAG 质检', icon: <ScanOutlined />, adminOnly: true },
    ],
  },
  {
    key: 'ops',
    label: '运维监控',
    icon: <MonitorOutlined />,
    children: [
      { path: '/ops', label: '运维监控', icon: <MonitorOutlined /> },
      { path: '/benchmark', label: '压测看板', icon: <ThunderboltOutlined />, adminOnly: true },
      { path: '/trace', label: 'Agent 轨迹', icon: <NodeIndexOutlined />, adminOnly: true },
    ],
  },
  {
    key: 'platform',
    label: '平台管理',
    icon: <SettingOutlined />,
    children: [
      // Token 中台原本独占一个分组（只有 1 项），并入平台管理
      { path: '/token', label: 'Token 中台', icon: <GoldOutlined /> },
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
  const items = flattenNav(isAdmin).filter((item) => item.mobileTab);
  return items.slice(0, 4);
}

/** 根据路径反查菜单文案，用于页面标题与文档标题 */
export function findNavLabel(path: string): string {
  for (const group of navGroups) {
    const hit = group.children.find((item) => item.path === path);
    if (hit) return hit.label;
  }
  return '';
}
