import { lazy } from 'react';

/**
 * 路由清单：桌面端与移动端共用同一份业务定义。
 *
 * - path：桌面路由；移动端自动挂到 /m + path
 * - adminOnly：与导航配置保持一致，由 RequireAdmin 兜底
 * - desktop / mobile：懒加载，首屏只加载登录页与布局壳
 */

export interface RouteDef {
  path: string;
  title: string;
  adminOnly?: boolean;
  desktop: ReturnType<typeof lazy>;
  /** 移动端独立页面；缺失时自动复用桌面页（并提示需适配） */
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
    path: '/search',
    title: '检索调试',
    desktop: lazy(() => import('../pages/apps/SearchPage')),
    mobile: lazy(() => import('../pages/apps/SearchMobile')),
  },
  {
    path: '/bid-review',
    title: '投标合规审核',
    desktop: lazy(() => import('../pages/apps/BidReviewPage')),
    mobile: lazy(() => import('../pages/apps/BidReviewMobile')),
  },
  {
    path: '/agents',
    title: '多 Agent 协作',
    desktop: lazy(() => import('../pages/apps/AgentsPage')),
    mobile: lazy(() => import('../pages/apps/AgentsMobile')),
  },
  {
    path: '/skills',
    title: '技能中心',
    desktop: lazy(() => import('../pages/apps/SkillsPage')),
    mobile: lazy(() => import('../pages/apps/SkillsMobile')),
  },
  {
    path: '/device',
    title: '设备通讯工作台',
    desktop: lazy(() => import('../pages/apps/DevicePage')),
    mobile: lazy(() => import('../pages/apps/DeviceMobile')),
  },
  {
    path: '/integrations',
    title: 'SaaS 集成',
    desktop: lazy(() => import('../pages/apps/IntegrationsPage')),
    mobile: lazy(() => import('../pages/apps/IntegrationsMobile')),
  },
  {
    path: '/kb',
    title: '知识库',
    desktop: lazy(() => import('../pages/knowledge/KbManagePage')),
    mobile: lazy(() => import('../pages/knowledge/KbManageMobile')),
  },
  {
    path: '/version',
    title: '索引版本',
    adminOnly: true,
    desktop: lazy(() => import('../pages/knowledge/VersionPage')),
    mobile: lazy(() => import('../pages/knowledge/VersionMobile')),
  },
  {
    path: '/eval-dashboard',
    title: '评测中心',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/EvalCenterPage')),
    mobile: lazy(() => import('../pages/eval/EvalCenterMobile')),
  },
  {
    path: '/benchmark',
    title: '压测看板',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/BenchmarkPage')),
    mobile: lazy(() => import('../pages/eval/BenchmarkMobile')),
  },
  {
    path: '/quality',
    title: '质量门禁',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/QualityPage')),
    mobile: lazy(() => import('../pages/eval/QualityMobile')),
  },
  {
    path: '/harness',
    title: '评测 Harness',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/HarnessPage')),
    mobile: lazy(() => import('../pages/eval/HarnessMobile')),
  },
  {
    path: '/trace',
    title: 'Agent 轨迹',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/TracePage')),
    mobile: lazy(() => import('../pages/eval/TraceMobile')),
  },
  {
    path: '/guard',
    title: '越权防护',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/GuardCenterPage')),
    mobile: lazy(() => import('../pages/eval/GuardCenterMobile')),
  },
  {
    path: '/loop-guard',
    title: '循环防护',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/LoopGuardPage')),
    mobile: lazy(() => import('../pages/eval/LoopGuardMobile')),
  },
  {
    path: '/rag-guard',
    title: 'RAG 质检',
    adminOnly: true,
    desktop: lazy(() => import('../pages/eval/RagGuardPage')),
    mobile: lazy(() => import('../pages/eval/RagGuardMobile')),
  },
  {
    path: '/token',
    title: 'Token 中台',
    desktop: lazy(() => import('../pages/token/TokenCenterPage')),
    mobile: lazy(() => import('../pages/token/TokenCenterMobile')),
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

/** 桌面端路由表 */
export const desktopRoutes = routeDefs.map((def) => ({
  path: def.path,
  title: def.title,
  adminOnly: def.adminOnly,
  Component: def.desktop,
}));

/** 移动端路由表：/m 前缀 */
export const mobileRoutes = routeDefs.map((def) => ({
  path: `/m${def.path}`,
  title: def.title,
  adminOnly: def.adminOnly,
  Component: def.mobile ?? def.desktop,
}));
