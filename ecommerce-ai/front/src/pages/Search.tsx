import { useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Modal,
  Space,
  Table,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { EyeOutlined, SearchOutlined } from '@ant-design/icons';
import { searchApi } from '../api';
import type { FileItem } from '../api/types';

const STATUS_COLOR: Record<string, string> = {
  PENDING: 'orange',
  APPROVED: 'green',
  REJECTED: 'red',
  INGESTED: 'blue',
};

/** 检索：文件检索（后端暂无独立检索端点，降级为文件列表 + 内容片段预览） */
export default function Search() {
  const [keyword, setKeyword] = useState('');
  const [rows, setRows] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewText, setPreviewText] = useState('');
  const [previewName, setPreviewName] = useState('');

  const doSearch = async (p = 1) => {
    if (!keyword.trim()) {
      message.warning('请输入检索关键词');
      return;
    }
    setLoading(true);
    try {
      const data = await searchApi.files({ page: p, size: 10, keyword: keyword.trim() });
      setRows(data.records);
      setTotal(data.total);
      setPage(p);
      setSearched(true);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  const openPreview = async (r: FileItem) => {
    setPreviewName(r.fileName);
    setPreviewText('加载中…');
    setPreviewOpen(true);
    try {
      const data = await searchApi.content(r.id);
      const text =
        data && typeof data === 'object' && typeof data.content === 'string'
          ? data.content
          : JSON.stringify(data ?? '');
      setPreviewText(text || '（无内容）');
    } catch {
      setPreviewText('内容加载失败');
    }
  };

  const columns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', key: 'fileName', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: FileItem['status']) => <Tag color={STATUS_COLOR[s] ?? 'default'}>{s}</Tag>,
    },
    { title: '上传人', dataIndex: 'uploaderName', key: 'uploaderName', width: 120 },
    { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '片段预览',
      key: 'action',
      width: 120,
      render: (_, r) => (
        <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => openPreview(r)}>
          查看片段
        </Button>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">检索</span>
      </div>
      <Alert
        type="warning"
        showIcon
        message="检索接口待接入"
        description="后端暂无独立检索端点，当前降级为「文件列表 + 内容片段预览」，仅覆盖已上传文件。"
        style={{ marginBottom: 12 }}
      />
      <Card className="enterprise-card">
        <Space.Compact style={{ width: '100%', maxWidth: 640 }}>
          <Input
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="输入关键词检索文件名"
            onPressEnter={() => doSearch(1)}
          />
          <Button
            type="primary"
            icon={<SearchOutlined />}
            loading={loading}
            onClick={() => doSearch(1)}
          >
            检索
          </Button>
        </Space.Compact>
        <div style={{ marginTop: 16 }}>
          <Table<FileItem>
            rowKey="id"
            loading={loading}
            dataSource={rows}
            columns={columns}
            pagination={{
              current: page,
              pageSize: 10,
              total,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => doSearch(p),
            }}
            locale={{
              emptyText: searched ? (
                <Empty description="未找到匹配文件" />
              ) : (
                <Empty description="输入关键词开始检索" />
              ),
            }}
          />
        </div>
      </Card>

      <Modal
        title={`片段预览：${previewName}`}
        open={previewOpen}
        onCancel={() => setPreviewOpen(false)}
        footer={null}
        width={720}
      >
        <pre
          style={{
            maxHeight: '60vh',
            overflow: 'auto',
            whiteSpace: 'pre-wrap',
            background: '#fafafa',
            padding: 12,
            borderRadius: 8,
            fontSize: 13,
          }}
        >
          {previewText}
        </pre>
      </Modal>
    </div>
  );
}
