import {
  Button,
  Collapse,
  Empty,
  Input,
  List,
  Modal,
  Progress,
  Segmented,
  Space,
  Spin,
  Tag,
  Typography,
} from 'antd';
import {
  ClusterOutlined,
  DownloadOutlined,
  EyeOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { formatDecimal } from '../../lib/format';
import type { ChatMode, SearchResult } from '../../api/types';
import { useSearch, type SearchScope } from './components/useSearch';
import styles from './Search.module.css';

/** 知识库检索（桌面）：按内容 / 按标题检索，结果可预览全文或下载 */
export default function SearchPage() {
  const search = useSearch();

  const renderResult = (item: SearchResult, index: number) => (
    <SectionCard key={index} flush className={styles.resultCard}>
      <div className={styles.resultBody}>
        <Space className={styles.resultHeader} wrap>
          <Tag color={item.matchType === 'title' ? 'purple' : 'blue'}>{item.fileName}</Tag>
          <StatusTag tone={item.matchType === 'title' ? 'info' : 'neutral'}>
            {item.matchType === 'title' ? '标题命中' : '内容命中'}
          </StatusTag>
          {item.matchType === 'content' && (
            <Typography.Text type="secondary" className={styles.metaText}>
              相关度：{formatDecimal(item.score, 3)}
            </Typography.Text>
          )}
        </Space>
        <Typography.Paragraph
          ellipsis={item.snippet ? { rows: 3, expandable: true, symbol: '展开' } : false}
          className={styles.snippet}
        >
          {item.snippet || (
            <span className={styles.snippetEmpty}>（按标题命中，无片段预览，可查看全文）</span>
          )}
        </Typography.Paragraph>
        {item.parentText ? (
          <Collapse
            ghost
            size="small"
            className={styles.parentCollapse}
            items={[
              {
                key: 'parent',
                label: (
                  <Space size={4}>
                    <ClusterOutlined className={styles.parentIcon} />
                    <span className={styles.metaText}>
                      子块命中 → 母块上下文（对话时实际喂给模型的内容）
                    </span>
                  </Space>
                ),
                children: <pre className={styles.parentPre}>{item.parentText}</pre>,
              },
            ]}
          />
        ) : null}
        <Space>
          <Button size="small" icon={<EyeOutlined />} onClick={() => search.preview(item)}>
            预览全文
          </Button>
          <Button
            size="small"
            icon={<DownloadOutlined />}
            loading={search.downloadingId === item.fileName}
            onClick={() => search.download(item)}
          >
            下载全文
          </Button>
        </Space>
      </div>
    </SectionCard>
  );

  return (
    <PageContainer
      title="检索调试"
      description="向量 + 关键词混合检索企业知识库，结果按文件聚合，可预览或下载全文；用于排查「入库了却搜不到」"
    >
      <SectionCard className={styles.searchCard}>
        <Space.Compact className={styles.searchBar}>
          <Input
            size="large"
            placeholder="输入检索内容，例如：电表误差校验规程；或按标题输入文件名关键字"
            value={search.query}
            onChange={(e) => search.setQuery(e.target.value)}
            onPressEnter={search.search}
            allowClear
          />
          <Button
            size="large"
            type="primary"
            icon={<SearchOutlined />}
            loading={search.loading}
            onClick={search.search}
          >
            搜索
          </Button>
        </Space.Compact>
        <div className={styles.toolbar}>
          <Segmented
            value={search.scope}
            onChange={(value) => search.setScope(value as SearchScope)}
            options={[
              { label: '按内容', value: 'content' },
              { label: '按标题', value: 'title' },
            ]}
          />
          <Segmented
            value={search.mode}
            onChange={(value) => search.setMode(value as ChatMode)}
            options={[
              { label: '快速模式', value: 'fast' },
              { label: '深度模式', value: 'deep' },
            ]}
          />
          <Typography.Text type="secondary" className={styles.metaText}>
            {search.scope === 'title'
              ? '按文件名关键字匹配；深度模式对标题检索不生效'
              : '向量 + 关键词检索文档内容，按文件聚合展示'}
          </Typography.Text>
        </div>
      </SectionCard>

      {search.searched && search.results.length === 0 && (
        <SectionCard className={styles.emptyCard}>
          <Empty description="未检索到相关内容" />
        </SectionCard>
      )}

      <Space direction="vertical" size={12} className={styles.results}>
        {search.results.map(renderResult)}
      </Space>

      {search.searched && (
        <SectionCard
          className={styles.sourcesCard}
          title="来源卡片"
          extra={
            search.scope === 'content' ? (
              <Typography.Text type="secondary" className={styles.metaText}>
                命中片段 {search.sources.length} 条（chunk 级结构化来源）
              </Typography.Text>
            ) : null
          }
        >
          {search.scope === 'title' ? (
            <Empty description="按标题检索不返回 chunk 级来源卡片，请切换到「按内容」查看结构化来源" />
          ) : search.sourcesLoading ? (
            <div className={styles.sourcesLoading}>
              <Spin /> 加载来源中...
            </div>
          ) : search.sources.length === 0 ? (
            <Empty description="无结构化来源" />
          ) : (
            <List
              grid={{ gutter: 12, xs: 1, md: 2 }}
              dataSource={search.sources}
              renderItem={(src) => (
                <List.Item>
                  <div className={styles.sourceCard}>
                    <Space className={styles.sourceHeader} wrap>
                      <Tag color="blue">{src.file}</Tag>
                      <Tag color="default">chunk: {src.chunk_id || '-'}</Tag>
                      {src.score != null && (
                        <Progress
                          percent={Math.round(Math.max(0, Math.min(1, src.score)) * 100)}
                          size="small"
                          className={styles.sourceProgress}
                          format={() => `score ${src.score?.toFixed(3)}`}
                        />
                      )}
                    </Space>
                    <Typography.Paragraph
                      ellipsis={src.snippet ? { rows: 2, expandable: true, symbol: '展开' } : false}
                      className={styles.snippet}
                    >
                      {src.snippet || <span className={styles.snippetEmpty}>（无摘要）</span>}
                    </Typography.Paragraph>
                    {src.char_start != null && src.char_end != null && (
                      <Typography.Text type="secondary" className={styles.metaText}>
                        字符区间 [{src.char_start}, {src.char_end})
                      </Typography.Text>
                    )}
                  </div>
                </List.Item>
              )}
            />
          )}
        </SectionCard>
      )}

      <Modal
        title={search.previewName}
        open={search.previewOpen}
        onCancel={search.closePreview}
        footer={null}
        width={800}
        destroyOnClose
      >
        {search.previewLoading ? (
          <div className={styles.sourcesLoading}>
            <Spin /> 加载全文中...
          </div>
        ) : search.previewText ? (
          <>
            {search.previewTruncated && (
              <Typography.Text type="warning" className={styles.previewWarn}>
                文件过大，已截断展示前约 {Math.round(search.previewText.length / 10000)} 万字，请下载查看完整内容。
              </Typography.Text>
            )}
            <pre className={styles.previewPre}>{search.previewText}</pre>
          </>
        ) : (
          <Empty description="暂无内容" />
        )}
      </Modal>
    </PageContainer>
  );
}
