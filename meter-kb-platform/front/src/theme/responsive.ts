import { useEffect, useState } from 'react';
import { Grid } from 'antd';

/**
 * 响应式工具：统一封装断点判断，避免各页面自己写 window.innerWidth。
 * 移动端独立路由的判定线是 768px（md）。
 */

export type BreakpointKey = 'xs' | 'sm' | 'md' | 'lg' | 'xl' | 'xxl';

export type Screens = Partial<Record<BreakpointKey, boolean>>;

/**
 * antd 栅格断点：xs<576 / sm≥576 / md≥768 / lg≥992 / xl≥1200 / xxl≥1600。
 * 返回各档位是否命中（含向下继承）。
 */
export function useScreens(): Screens {
  return Grid.useBreakpoint();
}

/** 是否移动端（<768px）。首帧按 window 同步计算，避免移动端首屏闪桌面布局。 */
export function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState<boolean>(() =>
    typeof window === 'undefined' ? false : window.innerWidth < 768,
  );

  useEffect(() => {
    const query = window.matchMedia('(max-width: 767px)');
    const handler = (event: MediaQueryListEvent) => setIsMobile(event.matches);
    setIsMobile(query.matches);
    query.addEventListener('change', handler);
    return () => query.removeEventListener('change', handler);
  }, []);

  return isMobile;
}
