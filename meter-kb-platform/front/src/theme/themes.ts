import type { ThemeConfig } from 'antd';
import { brand, neutral, radius, semantic } from './tokens';

/**
 * antd 5 主题配置（平台 A 品牌）。
 *
 * 分三层落地：
 * 1. token：全局 Seed / Alias 令牌，决定整体观感
 * 2. components：只覆写确实需要偏离默认的组件令牌
 * 3. cssVar：导出 CSS 变量，让自研组件能用同一套色值（var(--ant-color-primary)）
 */
export const antdTheme: ThemeConfig = {
  cssVar: true,
  token: {
    colorPrimary: brand.primary,
    colorInfo: brand.primary,
    colorLink: brand.primary,
    colorLinkHover: brand.primaryHover,
    colorSuccess: semantic.success,
    colorWarning: semantic.warning,
    colorError: semantic.error,

    colorText: neutral.text,
    colorTextSecondary: neutral.textSecondary,
    colorTextTertiary: neutral.textTertiary,
    colorBorder: neutral.border,
    colorBorderSecondary: neutral.borderSecondary,
    colorBgLayout: neutral.bgLayout,
    colorBgContainer: neutral.bgContainer,

    borderRadius: radius.md,
    borderRadiusLG: radius.lg,
    borderRadiusSM: radius.sm,

    fontFamily:
      '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
    fontSize: 14,
    controlHeight: 32,
  },
  components: {
    Layout: {
      siderBg: brand.sidebar,
      headerBg: neutral.bgContainer,
      bodyBg: neutral.bgLayout,
    },
    Menu: {
      darkItemBg: brand.sidebar,
      darkSubMenuItemBg: brand.sidebar,
      darkItemHoverBg: brand.sidebarHover,
      darkItemSelectedBg: brand.sidebarActive,
      darkItemSelectedColor: '#FFFFFF',
      itemBorderRadius: radius.sm,
      subMenuItemBorderRadius: radius.sm,
      itemHeight: 40,
      collapsedWidth: 64,
    },
    Card: {
      borderRadiusLG: radius.lg,
      bodyPadding: 20,
    },
    Table: {
      headerBg: neutral.bgHover,
      headerColor: neutral.textSecondary,
      rowHoverBg: neutral.bgHover,
      borderColor: neutral.borderSecondary,
      headerSplitColor: 'transparent',
      cellPaddingBlock: 12,
      cellPaddingInline: 16,
    },
    Tabs: {
      itemSelectedColor: brand.primary,
      inkBarColor: brand.primary,
      titleFontSize: 14,
    },
  },
};

/** 品牌展示信息：登录页、侧边栏、浏览器标题共用 */
export const brandInfo = {
  /** 产品名 */
  name: '智衡',
  /** 产品线 */
  product: 'KnowledgeCore',
  /** 一句话定位 */
  slogan: '企业知识中枢 · 让每一次问答精准、可量化、可溯源',
  /** 侧边栏标题 */
  shortName: '智衡 · KnowledgeCore',
  /** 品牌图形底色（Logo 占位块） */
  logoBg: brand.primary,
  /** 品牌图形前景色 */
  logoFg: '#FFFFFF',
  /** 登录页左侧品牌区渐变 */
  loginGradient: `linear-gradient(135deg, ${brand.sidebar} 0%, #101B33 55%, ${brand.primaryActive} 100%)`,
} as const;
