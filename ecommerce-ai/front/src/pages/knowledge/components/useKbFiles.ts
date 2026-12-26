import { useState } from 'react';
import { message } from 'antd';
import { fileApi, kbAdminApi } from '../../../api';
import type { FileItem, PageData } from '../../../api/types';
import { useAsync } from '../../../lib/useAsync';
import { PAGE_SIZE } from './kbMeta';

/** 文件列表数据范围：mine=我的文件，all=全部文件（ADMIN） */
export type FileScope = 'mine' | 'all';

/** 已提交的查询条件：对象换新即触发重新请求 */
interface FileQuery {
  page: number;
  status: string;
  keyword: string;
}

/**
 * 知识库文件列表：查询条件、分页与上传 / 审核 / 删除后的刷新集中在此，
 * 桌面端与移动端共用同一份实现，避免两套逻辑漂移。
 */
export function useKbFiles(scope: FileScope) {
  const [query, setQuery] = useState<FileQuery>({ page: 1, status: '', keyword: '' });
  /** 关键词草稿：只有点「查询」才提交，避免输入即请求 */
  const [keywordDraft, setKeywordDraft] = useState('');
  const [uploading, setUploading] = useState(false);

  const listQuery = useAsync<PageData<FileItem>>(
    () => {
      const api = scope === 'all' ? kbAdminApi.files : fileApi.list;
      return api({
        page: query.page,
        size: PAGE_SIZE,
        status: query.status || undefined,
        keyword: query.keyword || undefined,
      });
    },
    [scope, query],
  );

  /** 改状态筛选：回到第 1 页 */
  const changeStatus = (status: string) => setQuery((prev) => ({ ...prev, page: 1, status }));

  /** 提交关键词：回到第 1 页 */
  const submitKeyword = () =>
    setQuery((prev) => ({ ...prev, page: 1, keyword: keywordDraft.trim() }));

  const changePage = (page: number) => setQuery((prev) => ({ ...prev, page }));

  /** 切 tab 回到第 1 页，筛选条件保留（与旧版一致） */
  const resetPage = () => setQuery((prev) => ({ ...prev, page: 1 }));

  const upload = async (file: File) => {
    setUploading(true);
    try {
      await fileApi.upload(file);
      message.success(`${file.name} 上传成功`);
      resetPage();
    } catch {
      // 拦截器已提示
    } finally {
      setUploading(false);
    }
  };

  const remove = async (row: FileItem) => {
    try {
      await fileApi.remove(row.id);
      message.success('已删除');
      listQuery.reload();
    } catch {
      // 拦截器已提示
    }
  };

  const audit = async (row: FileItem, status: 'APPROVED' | 'REJECTED', remark?: string) => {
    try {
      await fileApi.audit(row.id, { status, remark });
      message.success(status === 'APPROVED' ? '已通过' : '已驳回');
      listQuery.reload();
    } catch {
      // 拦截器已提示
    }
  };

  const download = (row: FileItem) => {
    fileApi.download(row.id, row.fileName).catch(() => undefined);
  };

  /** 读取文件内容，供预览弹窗使用 */
  const loadContent = async (row: FileItem): Promise<string> => {
    const data = await fileApi.content(row.id);
    if (data && typeof data === 'object' && typeof data.content === 'string') {
      return data.content || '（无内容）';
    }
    return JSON.stringify(data ?? '') || '（无内容）';
  };

  return {
    rows: listQuery.data?.records ?? [],
    total: listQuery.data?.total ?? 0,
    loading: listQuery.loading,
    page: query.page,
    status: query.status,
    keywordDraft,
    setKeywordDraft,
    uploading,
    changeStatus,
    submitKeyword,
    changePage,
    resetPage,
    reload: listQuery.reload,
    upload,
    remove,
    audit,
    download,
    loadContent,
  };
}
