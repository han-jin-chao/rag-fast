import { useState } from 'react';
import {
  Button,
  Card,
  Collapse,
  Empty,
  Input,
  List,
  Modal,
  Progress,
  Segmented,
  Space,
  Tag,
  Typography,
  message,
} from 'antd';
import { ClusterOutlined, DownloadOutlined, EyeOutlined, SearchOutlined } from '@ant-design/icons';
import { fileApi, searchApi } from '../api';
import { structuredSearch } from '../api/structuredSearch';
import type { StructuredSource } from '../api/structuredSearch';
import type { ChatMode, SearchResult } from '../api/types';

type SearchScope = 'content' | 'title';

/** 知识库检索页：支持按内容 / 按标题检索，结果可预览全文或下载 */
export default function SearchPage() {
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

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space.Compact style={{ width: '100%' }}>
          <Input
            size="large"
            placeholder="输入检索内容，例如：电表误差校验规程；或按标题输入文件名关键字"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onPressEnter={handleSearch}
            allowClear
          />
          <Button
            size="large"
            type="primary"
            icon={<SearchOutlined />}
            loading={loading}
            onClick={handleSearch}
          >
            搜索
          </Button>
        </Space.Compact>
        <div style={{ marginTop: 12, display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center' }}>
          <Segmented
            value={scope}
            onChange={(value) => setScope(value as SearchScope)}
            options={[
              { label: '按内容', value: 'content' },
              { label: '按标题', value: 'title' },
            ]}
          />
          <Segmented
            value={mode}
            onChange={(value) => setMode(value as ChatMode)}
            options={[
              { label: '快速模式', value: 'fast' },
              { label: '深度模式', value: 'deep' },
            ]}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {scope === 'title'
              ? '按文件名关键字匹配；深度模式对标题检索不生效'
              : '向量 + 关键词检索文档内容，按文件聚合展示'}
          </Typography.Text>
        </div>
      </Card>

      {searched && results.length === 0 && (
        <Card>
          <Empty description="未检索到相关内容" />
        </Card>
      )}

      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        {results.map((item, index) => (
          <Card key={index} size="small">
            <Space style={{ marginBottom: 8 }} wrap>
              <Tag color={item.matchType === 'title' ? 'purple' : 'blue'}>{item.fileName}</Tag>
              <Tag color="default">{item.matchType === 'title' ? '标题命中' : '内容命中'}</Tag>
              {item.matchType === 'content' && (
                <Typography.Text type="secondary">
                  相关度：{item.score.toFixed(3)}
                </Typography.Text>
              )}
            </Space>
            <Typography.Paragraph
              ellipsis={
                item.snippet
                  ? { rows: 3, expandable: true, symbol: '展开' }
                  : false
              }
              style={{ marginBottom: 8, whiteSpace: 'pre-wrap' }}
            >
              {item.snippet || (
                <span style={{ color: '#999' }}>（按标题命中，无片段预览，可查看全文）</span>
              )}
            </Typography.Paragraph>
            {item.parentText ? (
              <Collapse
                ghost
                size="small"
                style={{ marginBottom: 8 }}
                items={[
                  {
                    key: 'parent',
                    label: (
                      <Space size={4}>
                        <ClusterOutlined style={{ color: '#722ed1' }} />
                        <span style={{ fontSize: 12 }}>
                          子块命中 → 母块上下文（对话时实际喂给模型的内容）
                        </span>
                      </Space>
                    ),
                    children: (
                      <pre
                        style={{
                          whiteSpace: 'pre-wrap',
                          wordBreak: 'break-word',
                          margin: 0,
                          fontSize: 12,
                          lineHeight: 1.7,
                          maxHeight: 320,
                          overflow: 'auto',
                          background: '#f7f8fa',
                          padding: 10,
                          borderRadius: 6,
                        }}
                      >
                        {item.parentText}
                      </pre>
                    ),
                  },
                ]}
              />
            ) : null}
            <Space>
              <Button
                size="small"
                icon={<EyeOutlined />}
                onClick={() => handlePreview(item)}
              >
                预览全文
              </Button>
              <Button
                size="small"
                icon={<DownloadOutlined />}
                loading={downloadingId === item.fileName}
                onClick={() => handleDownload(item)}
              >
                下载全文
              </Button>
            </Space>
          </Card>
        ))}
      </Space>

      {searched && (
        <Card
          title="来源卡片"
          extra={
            scope === 'content' ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                命中片段 {sources.length} 条（chunk 级结构化来源）
              </Typography.Text>
            ) : null
          }
          style={{ marginTop: 16 }}
        >
          {scope === 'title' ? (
            <Empty description="按标题检索不返回 chunk 级来源卡片，请切换到「按内容」查看结构化来源" />
          ) : sourcesLoading ? (
            <div style={{ textAlign: 'center', padding: 24 }}>加载来源中...</div>
          ) : sources.length === 0 ? (
            <Empty description="无结构化来源" />
          ) : (
            <List
              grid={{ gutter: 12, xs: 1, md: 2 }}
              dataSource={sources}
              renderItem={(src) => (
                <List.Item>
                  <Card size="small" type="inner">
                    <Space style={{ marginBottom: 8 }} wrap>
                      <Tag color="blue">{src.file}</Tag>
                      <Tag color="default">chunk: {src.chunk_id || '-'}</Tag>
                      {src.score != null && (
                        <Progress
                          percent={Math.round(Math.max(0, Math.min(1, src.score)) * 100)}
                          size="small"
                          style={{ width: 140, margin: 0 }}
                          format={() => `score ${src.score?.toFixed(3)}`}
                        />
                      )}
                    </Space>
                    <Typography.Paragraph
                      ellipsis={
                        src.snippet
                          ? { rows: 2, expandable: true, symbol: '展开' }
                          : false
                      }
                      style={{ marginBottom: 4, whiteSpace: 'pre-wrap' }}
                    >
                      {src.snippet || (
                        <span style={{ color: '#999' }}>（无摘要）</span>
                      )}
                    </Typography.Paragraph>
                    {src.char_start != null && src.char_end != null && (
                      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                        字符区间 [{src.char_start}, {src.char_end})
                      </Typography.Text>
                    )}
                  </Card>
                </List.Item>
              )}
            />
          )}
        </Card>
      )}

      <Modal
        title={previewName}
        open={previewOpen}
        onCancel={() => setPreviewOpen(false)}
        footer={null}
        width={800}
        destroyOnClose
      >
        {previewLoading ? (
          <div style={{ textAlign: 'center', padding: 40 }}>加载全文中...</div>
        ) : previewText ? (
          <>
            {previewTruncated && (
              <Typography.Text type="warning" style={{ display: 'block', marginBottom: 8 }}>
                文件过大，已截断展示前约 {Math.round(previewText.length / 10000)} 万字，请下载查看完整内容。
              </Typography.Text>
            )}
            <pre
              style={{
                maxHeight: '70vh',
                overflow: 'auto',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                margin: 0,
                fontFamily: 'inherit',
                fontSize: 13,
                lineHeight: 1.7,
              }}
            >
              {previewText}
            </pre>
          </>
        ) : (
          <Empty description="暂无内容" />
        )}
      </Modal>
    </div>
  );
}
