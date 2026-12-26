/**
 * 设计令牌（Design Tokens）—— 平台 A：智衡 · KnowledgeCore
 *
 * 依据：Ant Design 5 令牌四层模型（Seed → Map → Alias → Component），
 * 数值口径参考 Ant Design 布局规范（8px 网格基数、1440 画板、1200 内容宽）
 * 与 WCAG 2.1 AA（正文对比度 ≥4.5:1、控件 ≥24px、增强目标 44px）。
 *
 * 所有页面与组件只允许引用本文件导出的令牌，禁止硬编码色值与魔法数字。
 */

/** 品牌主色板（深靛蓝，面向企业知识资产场景） */
export const brand = {
  /** 主色：按钮、选中态、链接 */
  primary: '#1B4DFF',
  /** 主色悬停 */
  primaryHover: '#3D66FF',
  /** 主色按下 */
  primaryActive: '#1239CC',
  /** 主色浅底（选中背景、标签底） */
  primarySoft: '#EDF2FF',
  /** 主色描边 */
  primaryBorder: '#C7D5FF',
  /** 侧边栏底色（深海军蓝，与企业级深色导航一致） */
  sidebar: '#0B1220',
  /** 侧边栏选中底色 */
  sidebarActive: 'rgba(27, 77, 255, 0.22)',
  /** 侧边栏悬停底色 */
  sidebarHover: 'rgba(255, 255, 255, 0.08)',
} as const;

/** 功能色：语义状态，全站统一 */
export const semantic = {
  success: '#16A34A',
  successSoft: '#E8F7EE',
  warning: '#D97706',
  warningSoft: '#FEF4E6',
  error: '#DC2626',
  errorSoft: '#FDECEC',
  info: '#1B4DFF',
  infoSoft: '#EDF2FF',
} as const;

/** 中性色：文字与界面层级，按对比度分级 */
export const neutral = {
  /** 主文字：白底对比度约 15:1 */
  text: '#0F172A',
  /** 次要文字：约 7.4:1，可用于正文辅助说明 */
  textSecondary: '#475569',
  /** 占位/禁用文字：仅用于非关键信息 */
  textTertiary: '#94A3B8',
  /** 页面底色 */
  bgLayout: '#F5F7FB',
  /** 卡片/容器底色 */
  bgContainer: '#FFFFFF',
  /** 悬停底色 */
  bgHover: '#F8FAFC',
  /** 分割线/边框 */
  border: '#E2E8F0',
  /** 次级边框 */
  borderSecondary: '#F1F5F9',
} as const;

/**
 * 间距节奏：8px 网格基数（Ant Design 布局规范）。
 * 页面级用 gapXxl/gapXl，卡片内用 gapLg/gapMd，控件间用 gapSm/gapXs。
 */
export const space = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 24,
  xl: 32,
  xxl: 48,
} as const;

/** 圆角：卡片 12、控件 8、标签 6，保持三级层次 */
export const radius = {
  sm: 6,
  md: 8,
  lg: 12,
  pill: 999,
} as const;

/** 阴影：仅两级，避免视觉噪音 */
export const shadow = {
  card: '0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 3px rgba(15, 23, 42, 0.06)',
  cardHover: '0 4px 12px rgba(15, 23, 42, 0.08)',
  popover: '0 8px 24px rgba(15, 23, 42, 0.12)',
} as const;

/** 字体栈：不引外部字体，保证内网与离线环境可用 */
export const font = {
  family:
    '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
  /** 数字/编码类内容用等宽，保证对齐 */
  mono: '"SF Mono", "JetBrains Mono", Consolas, "Courier New", monospace',
  sizeXs: 12,
  sizeSm: 13,
  sizeMd: 14,
  sizeLg: 16,
  sizeXl: 20,
  sizeXxl: 24,
} as const;

/**
 * 断点：与 antd Grid 保持一致（xs<576 / sm≥576 / md≥768 / lg≥992 / xl≥1200 / xxl≥1600）。
 * 移动端独立路由的判定线是 md（768px）：<768 视为移动端。
 */
export const breakpoint = {
  xs: 576,
  sm: 576,
  md: 768,
  lg: 992,
  xl: 1200,
  xxl: 1600,
} as const;

/** 触控尺寸：移动端最低 44px（WCAG 2.5.5 AAA），桌面 32px 符合 AA */
export const control = {
  desktop: 32,
  mobile: 44,
  /** 移动端列表项最小高度 */
  listItem: 56,
} as const;

/** 层级：统一 managed，禁止组件各自写 magic z-index */
export const zIndex = {
  sticky: 10,
  drawer: 1000,
  modal: 1100,
  toast: 2000,
} as const;

/** 布局尺寸：侧边栏 232、顶栏 56、内容区最大 1200 */
export const layout = {
  siderWidth: 232,
  siderCollapsedWidth: 64,
  headerHeight: 56,
  contentMaxWidth: 1200,
  mobileHeaderHeight: 56,
  mobileTabBarHeight: 56,
} as const;
