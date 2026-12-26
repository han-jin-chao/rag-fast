import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * 统一异步加载：把 loading / error / data / reload 收敛到一处，
 * 避免每个页面重复写 setState + try/finally 样板。
 *
 * @param fetcher 返回 Promise 的加载函数（调用方用 useCallback 稳定）
 * @param deps    依赖变化时自动重跑
 *
 * 用法：
 *   const { data, loading, error, reload } = useAsync(() => api.list(), []);
 */
export function useAsync<T>(fetcher: () => Promise<T>, deps: readonly unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const alive = useRef(true);

  const reload = useCallback(async (): Promise<T | null> => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetcher();
      if (alive.current) setData(res);
      return res;
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e : new Error(String(e)));
      return null;
    } finally {
      if (alive.current) setLoading(false);
    }
    // fetcher 由调用方稳定，deps 变化时重建
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    alive.current = true;
    void reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  return { data, loading, error, reload };
}
