import { useState } from 'react';
import { message } from 'antd';
import { searchApi } from '../../../api';
import type { FileItem, PageData } from '../../../api/types';
import { useAsync } from '../../../lib/useAsync';
import { PAGE_SIZE } from './kbMeta';

/** 已提交的检索条件：对象换新即触发重新请求 */
interface SearchQuery {
  page: number;
  keyword: string;
}

const EMPTY_PAGE: PageData<FileItem> = { records: [], total: 0 };

/**
 * 文件检索：后端暂无独立检索端点，降级为「文件列表 + 内容片段预览」。
 * 只有点「检索」才发请求，桌面端与移动端共用。
 */
export function useFileSearch() {
  const [keyword, setKeyword] = useState('');
  const [applied, setApplied] = useState<SearchQuery | null>(null);

  const searchQuery = useAsync<PageData<FileItem>>(
    () =>
      applied
        ? searchApi.files({ page: applied.page, size: PAGE_SIZE, keyword: applied.keyword })
        : Promise.resolve(EMPTY_PAGE),
    [applied],
  );

  /** 发起检索；page 缺省回第 1 页 */
  const search = (page = 1) => {
    const trimmed = keyword.trim();
    if (!trimmed) {
      message.warning('请输入检索关键词');
      return;
    }
    setApplied({ page, keyword: trimmed });
  };

  /** 读取内容片段，供预览弹窗使用 */
  const loadContent = async (row: FileItem): Promise<string> => {
    const data = await searchApi.content(row.id);
    if (data && typeof data === 'object' && typeof data.content === 'string') {
      return data.content || '（无内容）';
    }
    return JSON.stringify(data ?? '') || '（无内容）';
  };

  return {
    keyword,
    setKeyword,
    search,
    rows: searchQuery.data?.records ?? [],
    total: searchQuery.data?.total ?? 0,
    loading: searchQuery.loading,
    page: applied?.page ?? 1,
    searched: applied !== null,
    loadContent,
  };
}
