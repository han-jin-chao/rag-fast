import { useState } from 'react';
import { Alert, Button, Input, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { EyeOutlined, SearchOutlined } from '@ant-design/icons';
import { formatDateTime } from '../../lib/format';
import {
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatusTag,
} from '../../components/ui';
import type { FileItem } from '../../api/types';
import { useFileSearch } from './components/useFileSearch';
import FilePreviewModal from './components/FilePreviewModal';
import { PAGE_SIZE, statusText, statusTone } from './components/kbMeta';
import styles from './SearchPage.module.css';

/**
 * 检索（桌面端）：后端暂无独立检索端点，降级为「文件列表 + 内容片段预览」，
 * 仅覆盖已上传文件。
 */
export default function SearchPage() {
  const search = useFileSearch();
  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);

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
      title: '上传人',
      dataIndex: 'uploaderName',
      key: 'uploaderName',
      width: 120,
      render: (name?: string) => name || '-',
    },
    {
      title: '时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 160,
      render: (time?: string) => formatDateTime(time),
    },
    {
      title: '片段预览',
      key: 'action',
      width: 120,
      render: (_, row) => (
        <Button
          type="link"
          size="small"
          icon={<EyeOutlined />}
          onClick={() => setPreviewFile(row)}
        >
          查看片段
        </Button>
      ),
    },
  ];

  return (
    <PageContainer title="检索调试" description="按关键词检索知识库文件，查看命中的内容片段；用于排查「入库了却搜不到」">
      <div className={styles.page}>
        <Alert
          type="warning"
          showIcon
          message="检索接口待接入"
          description="后端暂无独立检索端点，当前降级为「文件列表 + 内容片段预览」，仅覆盖已上传文件。"
        />
        <SectionCard title="关键词检索" description="输入文件名关键词，回车或点击检索">
          <Space.Compact className={styles.searchBar}>
            <Input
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
          </Space.Compact>
          <div className={styles.results}>
            <DataTable<FileItem>
              columns={columns}
              dataSource={search.rows}
              rowKey="id"
              loading={search.loading}
              pagination={{
                current: search.page,
                pageSize: PAGE_SIZE,
                total: search.total,
                showTotal: (count: number) => `共 ${count} 条`,
                onChange: (next: number) => search.search(next),
              }}
              emptyText={
                search.searched ? (
                  <EmptyState title="未找到匹配文件" description="换个关键词再试一次" />
                ) : (
                  <EmptyState title="输入关键词开始检索" description="支持按文件名检索已上传文件" />
                )
              }
            />
          </div>
        </SectionCard>
        <FilePreviewModal
          file={previewFile}
          loader={search.loadContent}
          onClose={() => setPreviewFile(null)}
        />
      </div>
    </PageContainer>
  );
}
