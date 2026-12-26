import { useState } from 'react';
import { Alert, Button, Input, Pagination, Skeleton } from 'antd';
import { EyeOutlined, SearchOutlined } from '@ant-design/icons';
import { formatDateTime } from '../../lib/format';
import { EmptyState, PageContainer, StatusTag } from '../../components/ui';
import type { FileItem } from '../../api/types';
import { useFileSearch } from './components/useFileSearch';
import FilePreviewModal from './components/FilePreviewModal';
import { PAGE_SIZE, statusText, statusTone } from './components/kbMeta';
import styles from './SearchMobile.module.css';

/** 检索（移动端）：结果改卡片列表，片段预览走底部抽屉 */
export default function SearchMobile() {
  const search = useFileSearch();
  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);

  const renderCard = (row: FileItem) => (
    <article className={styles.card} key={row.id}>
      <div className={styles.cardHead}>
        <span className={styles.fileName}>{row.fileName}</span>
        <StatusTag tone={statusTone(row.status)}>{statusText(row.status)}</StatusTag>
      </div>
      <div className={styles.cardMeta}>
        <span>{row.uploaderName || '未知上传人'}</span>
        <span>{formatDateTime(row.createTime)}</span>
      </div>
      <div className={styles.cardActions}>
        <Button size="middle" icon={<EyeOutlined />} onClick={() => setPreviewFile(row)}>
          查看片段
        </Button>
      </div>
    </article>
  );

  return (
    <PageContainer title="检索调试" description="按关键词检索知识库文件，查看命中的内容片段">
      <div className={styles.page}>
        <Alert
          type="warning"
          showIcon
          message="检索接口待接入"
          description="后端暂无独立检索端点，当前降级为「文件列表 + 内容片段预览」，仅覆盖已上传文件。"
        />
        <div className={styles.searchRow}>
          <Input
            className={styles.searchInput}
            value={search.keyword}
            onChange={(event) => search.setKeyword(event.target.value)}
            placeholder="输入关键词检索文件名"
            onPressEnter={() => search.search(1)}
          />
          <Button
            type="primary"
            icon={<SearchOutlined />}
            loading={search.loading}
            onClick={() => search.search(1)}
          >
            检索
          </Button>
        </div>

        {search.loading && search.rows.length === 0 ? (
          <Skeleton active paragraph={{ rows: 4 }} />
        ) : null}
        {!search.loading && search.rows.length === 0 ? (
          <EmptyState
            title={search.searched ? '未找到匹配文件' : '输入关键词开始检索'}
            description={
              search.searched ? '换个关键词再试一次' : '支持按文件名检索已上传文件'
            }
          />
        ) : null}
        <div className={styles.list}>{search.rows.map(renderCard)}</div>

        {search.total > PAGE_SIZE ? (
          <Pagination
            className={styles.pagination}
            current={search.page}
            pageSize={PAGE_SIZE}
            total={search.total}
            showSizeChanger={false}
            showLessItems
            onChange={(next) => search.search(next)}
          />
        ) : null}
      </div>

      <FilePreviewModal
        variant="drawer"
        file={previewFile}
        loader={search.loadContent}
        onClose={() => setPreviewFile(null)}
      />
    </PageContainer>
  );
}
