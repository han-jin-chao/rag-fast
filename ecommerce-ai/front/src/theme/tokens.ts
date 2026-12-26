/**
 * 设计令牌（Design Tokens）—— 平台 B：智销 · 工业品 AI 销售中台
 *
 * 依据：Ant Design 5 令牌四层模型（Seed → Map → Alias → Component），
 * 数值口径参考 Ant Design 布局规范（8px 网格基数、1440 画板、1200 内容宽）
 * 与 WCAG 2.1 AA（正文对比度 ≥4.5:1、控件 ≥24px、增强目标 44px）。
 *
 * 所有页面与组件只允许引用本文件导出的令牌，禁止硬编码色值与魔法数字。
 */

/** 品牌主色板（橙色，面向工业品销售场景，与平台 A 的深靛蓝彻底区分） */
export const brand = {
  /** 主色：按钮、选中态、链接 */
  primary: '#FF6A00',
  /** 主色悬停 */
  primaryHover: '#FF8533',
  /** 主色按下 */
  primaryActive: '#D95700',
  /** 主色浅底（选中背景、标签底） */
  primarySoft: '#FFF3E8',
  /** 主色描边 */
  primaryBorder: '#FFD4B0',
  /** 侧边栏底色（深暖褐，与平台 A 的冷调海军蓝区分） */
  sidebar: '#1F1509',
  /** 侧边栏选中底色 */
  sidebarActive: 'rgba(255, 106, 0, 0.24)',
  /** 侧边栏悬停底色 */
  sidebarHover: 'rgba(255, 255, 255, 0.08)',
} as const;

/** 功能色：语义状态。警示色避开品牌橙，改用琥珀色以免与主色混淆 */
export const semantic = {
  success: '#16A34A',
  successSoft: '#E8F7EE',
  warning: '#CA8A04',
  warningSoft: '#FEF6D8',
  error: '#DC2626',
  errorSoft: '#FDECEC',
  info: '#2563EB',
  infoSoft: '#EAF1FE',
} as const;

/** 中性色：暖灰，与冷灰的平台 A 形成差异化 */
export const neutral = {
  /** 主文字：白底对比度约 15:1 */
  text: '#1C1917',
  /** 次要文字：约 7:1，可用于正文辅助说明 */
  textSecondary: '#57534E',
  /** 占位/禁用文字：仅用于非关键信息 */
  textTertiary: '#A8A29E',
  /** 页面底色（暖灰） */
  bgLayout: '#FAF7F4',
  /** 卡片/容器底色 */
  bgContainer: '#FFFFFF',
  /** 悬停底色 */
  bgHover: '#FAF5F1',
  /** 分割线/边框 */
  border: '#E7E1DA',
  /** 次级边框 */
  borderSecondary: '#F2EDE8',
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
