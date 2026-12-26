import { useCallback, useEffect, useRef, useState } from 'react';

interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: Error | null;
}

interface UseAsyncOptions {
  /** 是否在挂载时立即执行，默认 true */
  immediate?: boolean;
  /** 依赖变化时是否保留上次数据（避免列表闪烁），默认 true */
  keepPrevious?: boolean;
}

interface UseAsyncResult<T> extends AsyncState<T> {
  /** 重新执行；可传参覆盖首次入参 */
  reload: () => void;
  /** 手动执行并返回结果，供事件回调使用 */
  run: () => Promise<T | null>;
  /** 手动写入数据（乐观更新场景） */
  setData: (value: T | null) => void;
}

/**
 * 统一异步数据获取：收敛 loading / error / data 三态，并丢弃过期响应。
 *
 * 解决原有页面里的三类问题：
 * 1. 每个页面自己写三个 useState + try/catch；
 * 2. 快速切换筛选条件时旧请求后到，覆盖新数据；
 * 3. 组件卸载后 setState 触发警告。
 */
export function useAsync<T>(
  fetcher: () => Promise<T>,
  deps: unknown[] = [],
  options: UseAsyncOptions = {},
): UseAsyncResult<T> {
  const { immediate = true, keepPrevious = true } = options;
  const [state, setState] = useState<AsyncState<T>>({
    data: null,
    loading: immediate,
    error: null,
  });

  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  /** 每次执行自增，只有最新一次的结果允许写回状态 */
  const requestIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const execute = useCallback(async (): Promise<T | null> => {
    const requestId = ++requestIdRef.current;
    setState((prev) => ({
      data: keepPrevious ? prev.data : null,
      loading: true,
      error: null,
    }));

    try {
      const result = await fetcherRef.current();
      if (mountedRef.current && requestId === requestIdRef.current) {
        setState({ data: result, loading: false, error: null });
      }
      return result;
    } catch (error) {
      if (mountedRef.current && requestId === requestIdRef.current) {
        setState({
          data: keepPrevious ? state.data : null,
          loading: false,
          error: error instanceof Error ? error : new Error(String(error)),
        });
      }
      return null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [keepPrevious]);

  useEffect(() => {
    if (!immediate) return;
    void execute();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, immediate, execute]);

  const setData = useCallback((value: T | null) => {
    setState({ data: value, loading: false, error: null });
  }, []);

  return {
    ...state,
    reload: () => void execute(),
    run: execute,
    setData,
  };
}
