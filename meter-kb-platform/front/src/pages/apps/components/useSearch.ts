import { useState } from 'react';
import { message } from 'antd';
import { fileApi, searchApi } from '../../../api';
import { structuredSearch, type StructuredSource } from '../../../api/structuredSearch';
import type { ChatMode, SearchResult } from '../../../api/types';

export type SearchScope = 'content' | 'title';

/**
 * 知识库检索控制器：按内容 / 按标题检索、结构化来源、全文预览与下载。
 * 桌面页（SearchPage）与移动页（SearchMobile）共用，逻辑与原 Search.tsx 一致。
 */
export function useSearch() {
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<ChatMode>('fast');
  const [scope, setScope] = useState<SearchScope>('content');
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  // 结构化来源（chunk 级）：用于「来源卡片」区
  const [sources, setSources] = useState<StructuredSource[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);

  // 全文预览弹窗状态
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewName, setPreviewName] = useState('');
  const [previewText, setPreviewText] = useState('');
  const [previewTruncated, setPreviewTruncated] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  // 下载全文的按钮 loading 状态
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const handleSearch = async () => {
    const trimmed = query.trim();
    if (!trimmed) return;
    // 标题检索不返回 chunk 级来源：先清空，避免残留上一次「按内容」的来源卡片
    const withSources = scope === 'content';
    setLoading(true);
    setSourcesLoading(withSources);
    if (!withSources) setSources([]);
    try {
      const data = await searchApi.search({ query: trimmed, mode, scope });
      setResults(data);
      setSearched(true);
    } catch {
      // 检索失败（后端降级或异常）：清空结果并保留已搜状态，提示由拦截器给出
      setResults([]);
      setSearched(true);
    } finally {
      setLoading(false);
    }
    if (!withSources) {
      setSourcesLoading(false);
      return;
    }
    // 结构化来源（chunk 级）：供来源卡片渲染，失败不阻塞主检索结果
    try {
      const res = await structuredSearch({
        question: trimmed,
        mode: mode as 'fast' | 'deep',
        k: 5,
      });
      if (res.degraded) {
        setSources([]);
        message.warning(res.error || '检索服务暂时不可用，来源不可信');
      } else {
        setSources(res.sources || []);
      }
    } catch {
      setSources([]);
    } finally {
      setSourcesLoading(false);
    }
  };

  const handlePreview = async (item: SearchResult) => {
    setPreviewName(item.fileName);
    setPreviewText('');
    setPreviewTruncated(false);
    setPreviewOpen(true);
    setPreviewLoading(true);
    try {
      const res = await fileApi.documentContent(item.fileName);
      setPreviewText(res.content);
      setPreviewTruncated(!!res.truncated);
    } catch {
      message.error('加载全文失败');
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleDownload = async (item: SearchResult) => {
    setDownloadingId(item.fileName);
    try {
      const res = await fileApi.documentContent(item.fileName);
      // 容器无法可靠读取原始文件（virtiofs 长中文文件名内容错乱），
      // 这里下载从索引还原的全文纯文本（.txt），保证内容正确
      const blob = new Blob([res.content], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const base = item.fileName.replace(/\.[^.]+$/, '');
      a.download = `${base || item.fileName}.txt`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch {
      message.error('下载全文失败');
    } finally {
      setDownloadingId(null);
    }
  };

  const closePreview = () => setPreviewOpen(false);

  return {
    query,
    setQuery,
    mode,
    setMode,
    scope,
    setScope,
    results,
    loading,
    searched,
    sources,
    sourcesLoading,
    previewOpen,
    previewName,
    previewText,
    previewTruncated,
    previewLoading,
    downloadingId,
    search: handleSearch,
    preview: handlePreview,
    download: handleDownload,
    closePreview,
  };
}
