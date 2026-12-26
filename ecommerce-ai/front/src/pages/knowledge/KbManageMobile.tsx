import { useState } from 'react';
import { Alert, Button, Drawer, Pagination, Popconfirm, Skeleton, Tabs, Upload } from 'antd';
import type { TabsProps } from 'antd';
import {
  CloudUploadOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EyeOutlined,
} from '@ant-design/icons';
import { useAuth } from '../../context/AuthContext';
import { formatBytes, formatDateTime } from '../../lib/format';
import { EmptyState, FilterBar, PageContainer, StatusTag } from '../../components/ui';
import type { FileItem } from '../../api/types';
import { useKbFiles } from './components/useKbFiles';
import FileFilterFields from './components/FileFilterFields';
import FilePreviewModal from './components/FilePreviewModal';
import VectorPanel from './components/VectorPanel';
import { PAGE_SIZE, statusText, statusTone } from './components/kbMeta';
import styles from './KbManageMobile.module.css';

type TabKey = 'mine' | 'all' | 'vectors';

/** 知识库（移动端）：文件改卡片列表，上传走底部按钮 + 抽屉 */
export default function KbManageMobile() {
  const { isAdmin } = useAuth();
  const [tab, setTab] = useState<TabKey>('mine');
  const [uploadOpen, setUploadOpen] = useState(false);
  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);

  const scope = isAdmin && tab === 'all' ? 'all' : 'mine';
  const files = useKbFiles(scope);

  const renderFilters = () => (
    <FileFilterFields
      status={files.status}
      keyword={files.keywordDraft}
      onStatusChange={files.changeStatus}
      onKeywordChange={files.setKeywordDraft}
      onSearch={files.submitKeyword}
    />
  );

  const renderCard = (row: FileItem) => (
    <article className={styles.card} key={row.id}>
      <div className={styles.cardHead}>
        <span className={styles.fileName}>{row.fileName}</span>
        <StatusTag tone={statusTone(row.status)}>{statusText(row.status)}</StatusTag>
      </div>
      <div className={styles.cardMeta}>
        <span>{formatBytes(row.fileSize)}</span>
        <span>{formatDateTime(row.createTime)}</span>
      </div>
      {row.uploaderName ? (
        <div className={styles.cardUploader}>上传人：{row.uploaderName}</div>
      ) : null}
      <div className={styles.cardActions}>
        <Button size="middle" icon={<EyeOutlined />} onClick={() => setPreviewFile(row)}>
          预览
        </Button>
        <Button size="middle" icon={<DownloadOutlined />} onClick={() => files.download(row)}>
          下载
        </Button>
        {isAdmin && row.status === 'PENDING' ? (
          <>
            <Button size="middle" onClick={() => files.audit(row, 'APPROVED')}>
              通过
            </Button>
            <Popconfirm
              title="确认驳回该文件？"
              onConfirm={() => files.audit(row, 'REJECTED', '内容不符合要求')}
            >
              <Button size="middle" danger>
                驳回
              </Button>
            </Popconfirm>
          </>
        ) : null}
        <Popconfirm title="确认删除该文件？" onConfirm={() => files.remove(row)}>
          <Button size="middle" danger icon={<DeleteOutlined />}>
            删除
          </Button>
        </Popconfirm>
      </div>
    </article>
  );

  const renderFileList = (emptyTitle: string, emptyDescription: string) => (
    <div className={styles.listBlock}>
      <FilterBar renderFields={renderFilters} onSearch={files.submitKeyword} />
      {files.loading && files.rows.length === 0 ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : null}
      {!files.loading && files.rows.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : null}
      <div className={styles.list}>{files.rows.map(renderCard)}</div>
      {files.total > PAGE_SIZE ? (
        <Pagination
          className={styles.pagination}
          current={files.page}
          pageSize={PAGE_SIZE}
          total={files.total}
          showSizeChanger={false}
          showLessItems
          onChange={(next) => files.changePage(next)}
        />
      ) : null}
    </div>
  );

  const tabItems: TabsProps['items'] = [
    {
      key: 'mine',
      label: '我的文件',
      children: renderFileList('暂无文件，请上传', '上传后可在列表中预览、下载与删除'),
    },
    ...(isAdmin
      ? [
          {
            key: 'all',
            label: '全部文件',
            children: renderFileList('暂无文件', '平台内还没有任何知识文件'),
          },
          { key: 'vectors', label: '向量库', children: <VectorPanel /> },
        ]
      : []),
  ];

  const handleTabChange = (next: string) => {
    const key = next as TabKey;
    setTab(key);
    if (key !== 'vectors') {
      files.resetPage();
    }
  };

  return (
    <PageContainer title="知识库" description="上传、审核知识文档，并查看入库与向量库状态">
      <div className={styles.page}>
        {isAdmin ? null : (
          <Alert type="info" showIcon message="全部文件与向量库管理仅管理员可见" />
        )}
        <Tabs activeKey={tab} onChange={handleTabChange} items={tabItems} />
      </div>

      {tab === 'mine' ? (
        <div className={styles.uploadBar}>
          <Button
            type="primary"
            block
            icon={<CloudUploadOutlined />}
            onClick={() => setUploadOpen(true)}
          >
            上传文件
          </Button>
        </div>
      ) : null}

      <Drawer
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        placement="bottom"
        height="auto"
        title="上传文件"
      >
        <Upload.Dragger
          multiple
          showUploadList={false}
          disabled={files.uploading}
          beforeUpload={(file) => {
            void files.upload(file);
            return false;
          }}
        >
          <p className="ant-upload-drag-icon">
            <CloudUploadOutlined />
          </p>
          <p className="ant-upload-text">点击选择文件上传</p>
          <p className="ant-upload-hint">支持 PDF / DOCX / XLSX / PPTX，单文件最大 50MB</p>
        </Upload.Dragger>
        <Button block onClick={() => setUploadOpen(false)}>
          完成
        </Button>
      </Drawer>

      <FilePreviewModal
        variant="drawer"
        file={previewFile}
        loader={files.loadContent}
        onClose={() => setPreviewFile(null)}
      />
    </PageContainer>
  );
}
