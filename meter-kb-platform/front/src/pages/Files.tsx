import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Card,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
  message,
} from 'antd';
import {
  DeleteOutlined,
  DownloadOutlined,
  InboxOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { fileApi } from '../api';
import type { FileItem, FileStatus } from '../api/types';

/** 状态对应的 Tag 颜色与文案 */
const STATUS_META: Record<FileStatus, { color: string; label: string }> = {
  PENDING: { color: 'orange', label: '待审核' },
  APPROVED: { color: 'blue', label: '已通过' },
  INGESTED: { color: 'green', label: '已入库' },
  REJECTED: { color: 'red', label: '已驳回' },
};

/** 格式化文件大小 */
function formatSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(2)} MB`;
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${size} B`;
}

/** 文件管理页：拖拽上传 + 我的文件表格 */
export default function FilesPage() {
  const [records, setRecords] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [status, setStatus] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(false);

  // 加载文件列表
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fileApi.list({ status, page, size });
      setRecords(data.records);
      setTotal(data.total);
    } finally {
      setLoading(false);
    }
  }, [status, page, size]);

  useEffect(() => {
    load();
  }, [load]);

  // 删除文件
  const handleDelete = async (id: number) => {
    await fileApi.remove(id);
    message.success('删除成功');
    load();
  };

  const columns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    {
      title: '大小',
      dataIndex: 'fileSize',
      width: 110,
      render: (value: number) => formatSize(value),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (value: FileStatus, record) => {
        const meta = STATUS_META[value];
        const tag = <Tag color={meta.color}>{meta.label}</Tag>;
        // 驳回状态展示驳回原因 tooltip
        return value === 'REJECTED' && record.auditRemark ? (
          <Tooltip title={`驳回原因：${record.auditRemark}`}>{tag}</Tooltip>
        ) : (
          tag
        );
      },
    },
    { title: '上传时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 160,
      render: (_, record) => (
        <Space>
          <Button
            type="link"
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => fileApi.download(record.id, record.fileName)}
          >
            下载
          </Button>
          <Popconfirm
            title="确定删除该文件？"
            onConfirm={() => handleDelete(record.id)}
          >
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Upload.Dragger
          accept=".docx,.pdf,.txt,.md,.xlsx,.xls,.pptx,.csv"
          showUploadList={false}
          customRequest={async ({ file, onSuccess, onError }) => {
            try {
              await fileApi.upload(file as File);
              message.success('上传成功，等待审核');
              onSuccess?.({});
              load();
            } catch (error) {
              onError?.(error as Error);
            }
          }}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <p className="ant-upload-text">点击或拖拽文件到此区域上传</p>
          <p className="ant-upload-hint">
            支持 .docx / .pdf / .txt / .md / .xlsx / .xls / .pptx / .csv，
            .doc 文件请先另存为 .docx 后再上传
          </p>
        </Upload.Dragger>
      </Card>

      <Card
        title="我的文件"
        extra={
          <Space>
            <Typography.Text type="secondary">状态筛选：</Typography.Text>
            <Select
              allowClear
              placeholder="全部状态"
              style={{ width: 140 }}
              value={status}
              onChange={(value) => {
                setStatus(value);
                setPage(1);
              }}
              options={Object.entries(STATUS_META).map(([value, meta]) => ({
                value,
                label: meta.label,
              }))}
            />
          </Space>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={records}
          pagination={{
            current: page,
            pageSize: size,
            total,
            showSizeChanger: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, s) => {
              setPage(p);
              setSize(s);
            },
          }}
        />
      </Card>
    </div>
  );
}