import { useState } from 'react';
import { Alert, Button, Popconfirm, Space, Tabs } from 'antd';
import type { TabsProps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, DownloadOutlined, EyeOutlined } from '@ant-design/icons';
import { useAuth } from '../../context/AuthContext';
import { formatBytes, formatDateTime } from '../../lib/format';
import {
  DataTable,
  EmptyState,
  FilterBar,
  PageContainer,
  SectionCard,
  StatusTag,
} from '../../components/ui';
import type { FileItem } from '../../api/types';
import { useKbFiles } from './components/useKbFiles';
import FileFilterFields from './components/FileFilterFields';
import FilePreviewModal from './components/FilePreviewModal';
import UploadPanel from './components/UploadPanel';
import VectorPanel from './components/VectorPanel';
import { PAGE_SIZE, statusText, statusTone } from './components/kbMeta';
import styles from './KbManagePage.module.css';

type TabKey = 'mine' | 'all' | 'vectors';

/** 知识库（桌面端）：我的文件 / 全部文件（ADMIN）/ 向量库（ADMIN） */
export default function KbManagePage() {
  const { isAdmin } = useAuth();
  const [tab, setTab] = useState<TabKey>('mine');
  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);

  const scope = isAdmin && tab === 'all' ? 'all' : 'mine';
  const files = useKbFiles(scope);

  const columns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', key: 'fileName', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (status: FileItem['status']) => (
        <StatusTag tone={statusTone(status)}>{statusText(status)}</StatusTag>
      ),
    },
    {
      title: '大小',
      dataIndex: 'fileSize',
      key: 'fileSize',
      width: 100,
      render: (size: number) => formatBytes(size),
    },
    {
      title: '上传人',
      dataIndex: 'uploaderName',
      key: 'uploaderName',
      width: 120,
      render: (name?: string) => name || '-',
    },
    {
      title: '上传时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 160,
      render: (time?: string) => formatDateTime(time),
    },
    {
      title: '操作',
      key: 'action',
      width: 260,
      render: (_, row) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            icon={<EyeOutlined />}
            onClick={() => setPreviewFile(row)}
          >
            预览
          </Button>
          <Button
            type="link"
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => files.download(row)}
          >
            下载
          </Button>
          {isAdmin && row.status === 'PENDING' ? (
            <>
              <Button type="link" size="small" onClick={() => files.audit(row, 'APPROVED')}>
                通过
              </Button>
              <Popconfirm
                title="确认驳回该文件？"
                onConfirm={() => files.audit(row, 'REJECTED', '内容不符合要求')}
              >
                <Button type="link" size="small" danger>
                  驳回
                </Button>
              </Popconfirm>
            </>
          ) : null}
          <Popconfirm title="确认删除该文件？" onConfirm={() => files.remove(row)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const renderFilters = () => (
    <FileFilterFields
      status={files.status}
      keyword={files.keywordDraft}
      onStatusChange={files.changeStatus}
      onKeywordChange={files.setKeywordDraft}
      onSearch={files.submitKeyword}
    />
  );

  const renderFileList = (emptyTitle: string, emptyDescription: string) => (
    <SectionCard title="文件列表" description={`共 ${files.total} 个文件`}>
      <div className={styles.filterRow}>
        <FilterBar renderFields={renderFilters} onSearch={files.submitKeyword} />
      </div>
      <DataTable<FileItem>
        columns={columns}
        dataSource={files.rows}
        rowKey="id"
        loading={files.loading}
        pagination={{
          current: files.page,
          pageSize: PAGE_SIZE,
          total: files.total,
          showTotal: (count: number) => `共 ${count} 个文件`,
          onChange: (next: number) => files.changePage(next),
        }}
        emptyText={<EmptyState title={emptyTitle} description={emptyDescription} />}
      />
    </SectionCard>
  );

  const tabItems: TabsProps['items'] = [
    {
      key: 'mine',
      label: '我的文件',
      children: (
        <div className={styles.stack}>
          <UploadPanel uploading={files.uploading} onUpload={(file) => void files.upload(file)} />
          {renderFileList('暂无文件，请上传', '上传后可在列表中预览、下载与删除')}
        </div>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: 'all',
            label: '全部文件',
            children: (
              <div className={styles.stack}>
                {renderFileList('暂无文件', '平台内还没有任何知识文件')}
              </div>
            ),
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
        <FilePreviewModal
          file={previewFile}
          loader={files.loadContent}
          onClose={() => setPreviewFile(null)}
        />
      </div>
    </PageContainer>
  );
}
