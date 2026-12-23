import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Upload,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  CloudUploadOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EyeOutlined,
  InboxOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import { fileApi, kbAdminApi } from '../api';
import { useAuth } from '../context/AuthContext';
import type { FileItem } from '../api/types';

const STATUS_COLOR: Record<string, string> = {
  PENDING: 'orange',
  APPROVED: 'green',
  REJECTED: 'red',
  INGESTED: 'blue',
};

const STATUS_OPTIONS = [
  { label: '全部', value: '' },
  { label: '待审核', value: 'PENDING' },
  { label: '已通过', value: 'APPROVED' },
  { label: '已驳回', value: 'REJECTED' },
  { label: '已入库', value: 'INGESTED' },
];

function formatSize(bytes: number): string {
  if (!bytes) return '-';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** 知识库：我的文件 / 全部文件（ADMIN）/ 向量库（ADMIN） */
export default function KbManage() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [tab, setTab] = useState('mine');
  const [rows, setRows] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('');
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewText, setPreviewText] = useState('');
  const [previewName, setPreviewName] = useState('');
  const [, setUploading] = useState(false);

  const [vecRows, setVecRows] = useState<Record<string, unknown>[]>([]);
  const [vecTotal, setVecTotal] = useState(0);
  const [vecPage, setVecPage] = useState(1);
  const [vecLoading, setVecLoading] = useState(false);
  const [ingestRunning, setIngestRunning] = useState(false);
  const [chunks, setChunks] = useState<Record<string, unknown>[]>([]);
  const [chunkOpen, setChunkOpen] = useState(false);

  const loadFiles = async (p = page, s = status, k = keyword) => {
    setLoading(true);
    try {
      const api = isAdmin && tab === 'all' ? kbAdminApi.files : fileApi.list;
      const data = await api({ page: p, size: 10, status: s || undefined, keyword: k || undefined });
      setRows(data.records);
      setTotal(data.total);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  const loadVectors = async (p = 1) => {
    setVecLoading(true);
    try {
      const data = await kbAdminApi.vectors({ page: p, size: 10 });
      setVecRows(data.records);
      setVecTotal(data.total);
      setVecPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setVecLoading(false);
    }
  };

  const loadIngestStatus = async () => {
    try {
      const s = await kbAdminApi.ingestStatus();
      setIngestRunning(!!s.running);
    } catch {
      // 忽略
    }
  };

  useEffect(() => {
    setPage(1);
    loadFiles(1);
    // 关键词通过搜索按钮触发，避免输入即请求
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, status]);

  useEffect(() => {
    if (tab === 'vectors') {
      loadVectors(1);
      loadIngestStatus();
    }
  }, [tab]);

  const uploadOne = async (file: File) => {
    setUploading(true);
    try {
      await fileApi.upload(file);
      message.success(`${file.name} 上传成功`);
      loadFiles(1);
    } catch {
      // 拦截器已提示
    } finally {
      setUploading(false);
    }
  };

  const preview = async (r: FileItem) => {
    setPreviewName(r.fileName);
    setPreviewText('加载中…');
    setPreviewOpen(true);
    try {
      const data = await fileApi.content(r.id);
      const text =
        data && typeof data === 'object' && typeof data.content === 'string'
          ? data.content
          : JSON.stringify(data ?? '');
      setPreviewText(text || '（无内容）');
    } catch {
      setPreviewText('内容加载失败');
    }
  };

  const download = (r: FileItem) => {
    fileApi.download(r.id, r.fileName).catch(() => undefined);
  };

  const removeFile = async (r: FileItem) => {
    await fileApi.remove(r.id);
    message.success('已删除');
    loadFiles(page);
  };

  const audit = async (r: FileItem, st: 'APPROVED' | 'REJECTED', remark?: string) => {
    await fileApi.audit(r.id, { status: st, remark });
    message.success(st === 'APPROVED' ? '已通过' : '已驳回');
    loadFiles(page);
  };

  const openChunks = async (r: Record<string, unknown>) => {
    const name = String(r.document ?? r.fileName ?? r.name ?? '');
    if (!name) {
      message.warning('该向量缺少文档名，无法查看片段');
      return;
    }
    setChunks([]);
    setChunkOpen(true);
    try {
      setChunks(await kbAdminApi.chunks(name));
    } catch {
      // 拦截器已提示
    }
  };

  const vecColumns: ColumnsType<Record<string, unknown>> =
    vecRows.length > 0
      ? Object.keys(vecRows[0]).map((k) => ({
          title: k,
          dataIndex: k,
          key: k,
          ellipsis: true,
          render: (v: unknown) =>
            typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? ''),
        }))
      : [];

  const fileColumns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', key: 'fileName', ellipsis: true },
    {
      title: '大小',
      dataIndex: 'fileSize',
      key: 'fileSize',
      width: 100,
      render: (v: number) => formatSize(v),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: FileItem['status']) => (
        <Tag color={STATUS_COLOR[s] ?? 'default'}>{s}</Tag>
      ),
    },
    { title: '上传人', dataIndex: 'uploaderName', key: 'uploaderName', width: 110 },
    { title: '上传时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 220,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => preview(r)}>
            预览
          </Button>
          <Button
            type="link"
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => download(r)}
          >
            下载
          </Button>
          {isAdmin && r.status === 'PENDING' ? (
            <>
              <Button type="link" size="small" onClick={() => audit(r, 'APPROVED')}>
                通过
              </Button>
              <Popconfirm
                title="确认驳回该文件？"
                onConfirm={() => audit(r, 'REJECTED', '内容不符合要求')}
              >
                <Button type="link" size="small" danger>
                  驳回
                </Button>
              </Popconfirm>
            </>
          ) : null}
          <Popconfirm title="确认删除该文件？" onConfirm={() => removeFile(r)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const tabItems = [
    {
      key: 'mine',
      label: '我的文件',
      children: (
        <>
          <Card className="enterprise-card" style={{ marginBottom: 16 }}>
            <Upload.Dragger
              multiple
              showUploadList={false}
              beforeUpload={async (file) => {
                await uploadOne(file);
                return false;
              }}
              style={{ marginBottom: 12 }}
            >
              <p className="ant-upload-drag-icon">
                <CloudUploadOutlined />
              </p>
              <p className="ant-upload-text">点击或拖拽文件到此处上传</p>
              <p className="ant-upload-hint">
                支持 PDF / DOCX / XLSX / PPTX，单文件最大 50MB
              </p>
            </Upload.Dragger>
            <Space wrap>
              <Tag color="blue">共 {total} 个文件</Tag>
              <Select
                value={status}
                onChange={(v) => setStatus(v)}
                options={STATUS_OPTIONS}
                style={{ width: 120 }}
              />
              <Input.Search
                allowClear
                placeholder="搜索文件名"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onSearch={() => loadFiles(1)}
                style={{ width: 240 }}
              />
            </Space>
          </Card>
          <Card className="enterprise-card">
            <Table<FileItem>
              rowKey="id"
              loading={loading}
              dataSource={rows}
              columns={fileColumns}
              pagination={{
                current: page,
                pageSize: 10,
                total,
                showTotal: (t) => `共 ${t} 个文件`,
                onChange: (p) => {
                  setPage(p);
                  loadFiles(p);
                },
              }}
              locale={{ emptyText: <Empty description="暂无文件，请上传" /> }}
            />
          </Card>
        </>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: 'all',
            label: '全部文件',
            children: (
              <Card className="enterprise-card">
                <Space style={{ marginBottom: 12 }}>
                  <Select
                    value={status}
                    onChange={(v) => setStatus(v)}
                    options={STATUS_OPTIONS}
                    style={{ width: 120 }}
                  />
                  <Input.Search
                    allowClear
                    placeholder="搜索文件名"
                    value={keyword}
                    onChange={(e) => setKeyword(e.target.value)}
                    onSearch={() => loadFiles(1)}
                    style={{ width: 240 }}
                  />
                </Space>
                <Table<FileItem>
                  rowKey="id"
                  loading={loading}
                  dataSource={rows}
                  columns={fileColumns}
                  pagination={{
                    current: page,
                    pageSize: 10,
                    total,
                    showTotal: (t) => `共 ${t} 个文件`,
                    onChange: (p) => {
                      setPage(p);
                      loadFiles(p);
                    },
                  }}
                  locale={{ emptyText: <Empty description="暂无文件" /> }}
                />
              </Card>
            ),
          },
        ]
      : []),
    ...(isAdmin
      ? [
          {
            key: 'vectors',
            label: '向量库',
            children: (
              <Card
                className="enterprise-card"
                title={
                  <Space>
                    <InboxOutlined />
                    向量库
                    {ingestRunning ? <Tag color="processing">入库中</Tag> : <Tag>空闲</Tag>}
                  </Space>
                }
                extra={
                  <Space>
                    <Popconfirm title="确认重建索引？" onConfirm={() => kbAdminApi.rebuild()}>
                      <Button size="small">重建索引</Button>
                    </Popconfirm>
                    <Popconfirm title="确认触发入库？" onConfirm={() => kbAdminApi.ingest()}>
                      <Button size="small">入库</Button>
                    </Popconfirm>
                    <Popconfirm title="确认同步文件？" onConfirm={() => kbAdminApi.syncFiles()}>
                      <Button size="small">同步文件</Button>
                    </Popconfirm>
                    <Popconfirm
                      title="确认清空全部向量？"
                      onConfirm={async () => {
                        await kbAdminApi.clearVectors();
                        loadVectors(1);
                      }}
                    >
                      <Button size="small" danger>
                        清空向量
                      </Button>
                    </Popconfirm>
                    <Button size="small" icon={<ReloadOutlined />} onClick={() => loadVectors(1)} />
                  </Space>
                }
              >
                <Table<Record<string, unknown>>
                  rowKey={(_, i) => String(i)}
                  loading={vecLoading}
                  dataSource={vecRows}
                  columns={vecColumns}
                  pagination={{
                    current: vecPage,
                    pageSize: 10,
                    total: vecTotal,
                    showTotal: (t) => `共 ${t} 条向量`,
                    onChange: (p) => loadVectors(p),
                  }}
                  locale={{ emptyText: <Empty description="暂无向量" /> }}
                  expandable={{
                    expandedRowRender: (r) => (
                      <Button size="small" onClick={() => openChunks(r)}>
                        查看文档片段
                      </Button>
                    ),
                  }}
                />
              </Card>
            ),
          },
        ]
      : []),
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">知识库</span>
      </div>
      {!isAdmin ? (
        <Alert
          type="info"
          showIcon
          message="全部文件与向量库管理仅管理员可见"
          style={{ marginBottom: 12 }}
        />
      ) : null}
      <Tabs activeKey={tab} onChange={setTab} items={tabItems} />

      <Modal
        title={`预览：${previewName}`}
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

      <Modal
        title="文档片段"
        open={chunkOpen}
        onCancel={() => setChunkOpen(false)}
        footer={null}
        width={720}
      >
        {chunks.length ? (
          chunks.map((c, i) => (
            <div
              key={i}
              style={{
                padding: '8px 12px',
                borderBottom: '1px solid #f0f0f0',
                fontSize: 13,
              }}
            >
              <Tag>#{i + 1}</Tag>
              <span>{String(c.text ?? c.content ?? c.chunk ?? JSON.stringify(c))}</span>
            </div>
          ))
        ) : (
          <Empty description="暂无片段" />
        )}
      </Modal>
    </div>
  );
}
