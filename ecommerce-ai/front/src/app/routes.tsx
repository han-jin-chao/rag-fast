import { lazy } from 'react';

/**
 * 路由清单：桌面端与移动端共用同一份业务定义。
 * path 为桌面路由；移动端自动挂到 /m + path。
 */

export interface RouteDef {
  path: string;
  title: string;
  adminOnly?: boolean;
  desktop: ReturnType<typeof lazy>;
  mobile?: ReturnType<typeof lazy>;
}

export const routeDefs: RouteDef[] = [
  {
    path: '/dashboard',
    title: '仪表盘',
    desktop: lazy(() => import('../pages/overview/DashboardPage')),
    mobile: lazy(() => import('../pages/overview/DashboardMobile')),
  },
  {
    path: '/chat',
    title: '智能问答',
    desktop: lazy(() => import('../pages/apps/ChatPage')),
    mobile: lazy(() => import('../pages/apps/ChatMobile')),
  },
  {
    path: '/agents',
    title: 'Agent 协作',
    desktop: lazy(() => import('../pages/apps/AgentsPage')),
    mobile: lazy(() => import('../pages/apps/AgentsMobile')),
  },
  {
    path: '/catalog',
    title: '商品中心',
    desktop: lazy(() => import('../pages/apps/CatalogPage')),
    mobile: lazy(() => import('../pages/apps/CatalogMobile')),
  },
  {
    path: '/customer-service',
    title: 'AI 客服',
    desktop: lazy(() => import('../pages/apps/CustomerServicePage')),
    mobile: lazy(() => import('../pages/apps/CustomerServiceMobile')),
  },
  {
    path: '/kb',
    title: '知识库',
    desktop: lazy(() => import('../pages/knowledge/KbManagePage')),
    mobile: lazy(() => import('../pages/knowledge/KbManageMobile')),
  },
  {
    path: '/search',
    title: '检索调试',
    desktop: lazy(() => import('../pages/knowledge/SearchPage')),
    mobile: lazy(() => import('../pages/knowledge/SearchMobile')),
  },
  {
    path: '/materials',
    title: '素材库',
    desktop: lazy(() => import('../pages/knowledge/MaterialsPage')),
    mobile: lazy(() => import('../pages/knowledge/MaterialsMobile')),
  },
  {
    path: '/material-center',
    title: '素材标签与生成',
    desktop: lazy(() => import('../pages/knowledge/MaterialCenterPage')),
    mobile: lazy(() => import('../pages/knowledge/MaterialCenterMobile')),
  },
  {
    path: '/data-platform',
    title: '数据中台',
    desktop: lazy(() => import('../pages/knowledge/DataPlatformPage')),
    mobile: lazy(() => import('../pages/knowledge/DataPlatformMobile')),
  },
  {
    path: '/sales-assess',
    title: '销售考核',
    desktop: lazy(() => import('../pages/governance/SalesAssessPage')),
    mobile: lazy(() => import('../pages/governance/SalesAssessMobile')),
  },
  {
    path: '/mcp-registry',
    title: 'MCP 注册中心',
    desktop: lazy(() => import('../pages/governance/McpRegistryPage')),
    mobile: lazy(() => import('../pages/governance/McpRegistryMobile')),
  },
  {
    path: '/agent-cluster',
    title: 'Agent 集群',
    desktop: lazy(() => import('../pages/governance/AgentClusterPage')),
    mobile: lazy(() => import('../pages/governance/AgentClusterMobile')),
  },
  {
    path: '/eval-center',
    title: '评测中心',
    adminOnly: true,
    desktop: lazy(() => import('../pages/quality/EvalCenterPage')),
    mobile: lazy(() => import('../pages/quality/EvalCenterMobile')),
  },
  {
    path: '/benchmark',
    title: '压测看板',
    adminOnly: true,
    desktop: lazy(() => import('../pages/quality/BenchmarkPage')),
    mobile: lazy(() => import('../pages/quality/BenchmarkMobile')),
  },
  {
    path: '/quality',
    title: '质量门禁',
    adminOnly: true,
    desktop: lazy(() => import('../pages/quality/QualityPage')),
    mobile: lazy(() => import('../pages/quality/QualityMobile')),
  },
  {
    path: '/trace',
    title: 'Agent 轨迹',
    adminOnly: true,
    desktop: lazy(() => import('../pages/quality/TracePage')),
    mobile: lazy(() => import('../pages/quality/TraceMobile')),
  },
  {
    path: '/token',
    title: 'Token 中台',
    adminOnly: true,
    desktop: lazy(() => import('../pages/platform/TokenCenterPage')),
    mobile: lazy(() => import('../pages/platform/TokenCenterMobile')),
  },
  {
    path: '/config',
    title: '配置中心',
    adminOnly: true,
    desktop: lazy(() => import('../pages/platform/ConfigPage')),
    mobile: lazy(() => import('../pages/platform/ConfigMobile')),
  },
  {
    path: '/audit',
    title: '审核管理',
    adminOnly: true,
    desktop: lazy(() => import('../pages/platform/AuditPage')),
    mobile: lazy(() => import('../pages/platform/AuditMobile')),
  },
  {
    path: '/users',
    title: '用户管理',
    adminOnly: true,
    desktop: lazy(() => import('../pages/platform/UsersPage')),
    mobile: lazy(() => import('../pages/platform/UsersMobile')),
  },
  {
    path: '/ops',
    title: '运维监控',
    desktop: lazy(() => import('../pages/ops/OpsMonitorPage')),
    mobile: lazy(() => import('../pages/ops/OpsMonitorMobile')),
  },
];

export const desktopRoutes = routeDefs.map((def) => ({
  path: def.path,
  title: def.title,
  adminOnly: def.adminOnly,
  Component: def.desktop,
}));

export const mobileRoutes = routeDefs.map((def) => ({
  path: `/m${def.path}`,
  title: def.title,
  adminOnly: def.adminOnly,
  Component: def.mobile ?? def.desktop,
}));
