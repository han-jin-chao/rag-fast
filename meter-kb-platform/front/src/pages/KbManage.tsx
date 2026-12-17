import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import {
  CheckCircleOutlined,
  ClearOutlined,
  CloudUploadOutlined,
  DashboardOutlined,
  DeleteOutlined,
  DownloadOutlined,
  InboxOutlined,
  ReloadOutlined,
  SyncOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { adminKbApi, fileApi, opsApi } from '../api';
import type { FileItem, FileStatus, VectorFileItem, VectorStats } from '../api/types';

/** 文件状态对应的 Tag 颜色与文案 */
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

/**
 * 知识库管理（仅管理员）：
 *  - 文件管理：查看全部用户上传的知识库文件，可下载 / 删除，可手动触发增量入库
 *  - 向量库：查看各文件向量块数，可删除单个文件向量或一键清空全部向量
 */
export default function KbManage() {
  // 文件列表状态
  const [records, setRecords] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [status, setStatus] = useState<string | undefined>(undefined);
  const [filesLoading, setFilesLoading] = useState(false);

  // 向量库状态
  const [vectors, setVectors] = useState<VectorStats>({ files: [], fileCount: 0, chunkCount: 0 });
  const [vectorLoading, setVectorLoading] = useState(false);
  const [vectorActionLoading, setVectorActionLoading] = useState(false);

  // 增量入库 / 存量同步状态
  const [ingesting, setIngesting] = useState(false);
  const [syncing, setSyncing] = useState(false);

  // 入库监控：实时进度 + 全量口径统计
  const [progress, setProgress] = useState<Record<string, any>>({});
  const [overview, setOverview] = useState<{
    files: number;
    chunks: number;
    pending: number;
  }>({ files: 0, chunks: 0, pending: 0 });

  const chunkMap = useMemo(() => {
    const map: Record<string, number> = {};
    vectors.files.forEach((f) => {
      map[f.fileName] = f.chunks;
    });
    return map;
  }, [vectors.files]);

  const loadOverview = useCallback(async () => {
    try {
      const ov = await opsApi.overview();
      setOverview({
        files: ov?.documents?.files ?? 0,
        chunks: ov?.documents?.chunks ?? 0,
        pending: ov?.documents?.pending ?? 0,
      });
    } catch {
      /* 监控数据不可用时仅影响统计展示 */
    }
  }, []);

  const loadProgress = useCallback(async () => {
    try {
      setProgress(await opsApi.ingestProgress());
    } catch {
      /* 忽略 */
    }
  }, []);

  useEffect(() => {
    loadOverview();
    loadProgress();
  }, [loadOverview, loadProgress]);

  // 入库期间每 2 秒刷新实时进度
  useEffect(() => {
    const running = !!progress.running;
    if (!running) return;
    const timer = setInterval(loadProgress, 2000);
    return () => clearInterval(timer);
  }, [progress.running, loadProgress]);

  const loadFiles = useCallback(async () => {
    setFilesLoading(true);
    try {
      const data = await adminKbApi.files({ status, page, size });
      setRecords(data.records);
      setTotal(data.total);
    } finally {
      setFilesLoading(false);
    }
  }, [status, page, size]);

  const loadVectors = useCallback(async () => {
    setVectorLoading(true);
    try {
      setVectors(await adminKbApi.vectors());
    } finally {
      setVectorLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  useEffect(() => {
    loadVectors();
  }, [loadVectors]);

  /** 手动触发增量入库：后端异步执行，这里轮询 AI 服务任务状态直到结束 */
  const handleIngest = async () => {
    setIngesting(true);
    try {
      await adminKbApi.ingest();
      const started = Date.now();
      let seenRunning = false;
      for (;;) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        const st = await adminKbApi.ingestStatus();
        if (st.running) seenRunning = true;
        if (seenRunning && !st.running) {
          message.success('增量入库完成');
          break;
        }
        // 30 秒内任务从未进入 running：说明没有待入库文件（或任务已瞬间结束）
        if (!seenRunning && Date.now() - started > 30_000) {
          message.info('当前没有待入库的文件');
          break;
        }
        if (Date.now() - started > 10 * 60_000) {
          message.warning('入库超时，请稍后刷新查看结果');
          break;
        }
      }
    } finally {
      setIngesting(false);
      loadFiles();
      loadVectors();
      loadOverview();
      loadProgress();
    }
  };

  /** 把向量库中已有但无上传记录的存量语料补登到文件管理 */
  const handleSyncFiles = async () => {
    setSyncing(true);
    try {
      const count = await adminKbApi.syncFiles();
      message.success(count > 0 ? `已同步 ${count} 个存量文件` : '没有需要补登的文件');
      loadFiles();
    } finally {
      setSyncing(false);
    }
  };

  /** 删除文件（含向量与物理文件） */
  const handleDeleteFile = async (id: number) => {
    await adminKbApi.removeFile(id);
    message.success('删除成功');
    loadFiles();
    loadVectors();
  };

  /** 删除单个文件的向量（保留物理文件，可重新入库） */
  const handleDeleteVector = async (fileName: string) => {
    setVectorActionLoading(true);
    try {
      await adminKbApi.deleteVector(fileName);
      message.success('已删除该文件的向量');
      loadVectors();
      loadFiles();
    } finally {
      setVectorActionLoading(false);
    }
  };

  /** 一键清空全部向量 */
  const handleClearVectors = async () => {
    setVectorActionLoading(true);
    try {
      await adminKbApi.clearVectors();
      message.success('已清空全部向量，可点击「立即增量入库」重新灌入');
      loadVectors();
      loadFiles();
    } finally {
      setVectorActionLoading(false);
    }
  };

  const fileColumns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    { title: '上传人', dataIndex: 'uploaderName', width: 120, render: (v: string) => v || '系统同步' },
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
        return value === 'REJECTED' && record.auditRemark ? (
          <Tooltip title={`驳回原因：${record.auditRemark}`}>{tag}</Tooltip>
        ) : (
          tag
        );
      },
    },
    {
      title: '文件入库',
      dataIndex: 'ingested',
      width: 100,
      render: (value: number) =>
        value === 1 ? <Tag color="green">已入库</Tag> : <Tag>未入库</Tag>,
    },
    {
      title: '向量入库',
      key: 'chunks',
      width: 120,
      render: (_, record) => {
        const chunks = chunkMap[record.fileName] ?? 0;
        return chunks > 0 ? (
          <Tag color="green" icon={<CheckCircleOutlined />}>
            {chunks} 块
          </Tag>
        ) : (
          <Tag color="red" icon={<WarningOutlined />}>
            未入库
          </Tag>
        );
      },
    },
    { title: '上传时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 150,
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
            title="确定删除该文件？将同时删除其向量与物理文件"
            onConfirm={() => handleDeleteFile(record.id)}
          >
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const vectorColumns: ColumnsType<VectorFileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    { title: '向量块数', dataIndex: 'chunks', width: 120 },
    {
      title: '操作',
      width: 140,
      render: (_, record) => (
        <Popconfirm
          title={`确定删除「${record.fileName}」的向量？`}
          description="物理文件会保留，可重新入库"
          onConfirm={() => handleDeleteVector(record.fileName)}
        >
          <Button
            type="link"
            size="small"
            danger
            icon={<DeleteOutlined />}
            disabled={vectorActionLoading}
          >
            删除向量
          </Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" size={4}>
          <Typography.Text strong style={{ fontSize: 16 }}>
            知识库管理
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            管理全部知识库文件与向量库；新增文件走增量入库，只灌入向量库中不存在的文件，不会重复切块。
          </Typography.Text>
        </Space>
      </Card>

      <Tabs
        items={[
          {
            key: 'files',
            label: '文件管理',
            children: (
              <Card
                title="全部知识库文件"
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
                    <Tooltip title="把向量库中已有但未登记的文件补登到列表">
                      <Button
                        icon={<SyncOutlined />}
                        loading={syncing}
                        onClick={handleSyncFiles}
                      >
                        同步存量文件
                      </Button>
                    </Tooltip>
                    <Button
                      type="primary"
                      icon={ingesting ? <ReloadOutlined spin /> : <InboxOutlined />}
                      loading={ingesting}
                      onClick={handleIngest}
                    >
                      {ingesting ? '增量入库中…' : '立即增量入库'}
                    </Button>
                  </Space>
                }
              >
                <Table
                  rowKey="id"
                  loading={filesLoading}
                  columns={fileColumns}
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
            ),
          },
          {
            key: 'vectors',
            label: '向量库',
            children: (
              <Card>
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={8}>
                    <Statistic title="向量文件数" value={vectors.fileCount} loading={vectorLoading} />
                  </Col>
                  <Col span={8}>
                    <Statistic title="向量块总数" value={vectors.chunkCount} loading={vectorLoading} />
                  </Col>
                  <Col span={8}>
                    <Card size="small" style={{ background: '#fff2f0', borderColor: '#ffccc7' }}>
                      <Typography.Text strong type="danger">
                        危险操作
                      </Typography.Text>
                      <div style={{ marginTop: 8 }}>
                        <Button
                          danger
                          icon={<ClearOutlined />}
                          loading={vectorActionLoading}
                          onClick={() =>
                            Modal.confirm({
                              title: '一键清空全部向量？',
                              content:
                                '将删除向量库中的全部向量（保留物理文档与文件记录）。清空后知识库将检索不到任何内容，需重新点击「立即增量入库」才会恢复。',
                              okText: '确认清空',
                              okButtonProps: { danger: true },
                              cancelText: '取消',
                              onOk: handleClearVectors,
                            })
                          }
                        >
                          一键清空全部向量
                        </Button>
                      </div>
                    </Card>
                  </Col>
                </Row>

                <Table
                  rowKey="fileName"
                  loading={vectorLoading}
                  columns={vectorColumns}
                  dataSource={vectors.files}
                  pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 个文件` }}
                  locale={{ emptyText: '向量库为空' }}
                />
              </Card>
            ),
          },
          {
            key: 'monitor',
            label: (
              <Space>
                入库监控
                {overview.pending > 0 ? (
                  <Badge count={overview.pending} size="small" />
                ) : null}
              </Space>
            ),
            children: (
              <Card
                title={
                  <Space>
                    <DashboardOutlined />
                    <span>文件 / 向量入库监控</span>
                  </Space>
                }
                extra={
                  <Space>
                    <Button size="small" icon={<ReloadOutlined />} onClick={() => { loadOverview(); loadProgress(); }}>
                      刷新
                    </Button>
                    <Button
                      size="small"
                      type="primary"
                      icon={ingesting ? <ReloadOutlined spin /> : <CloudUploadOutlined />}
                      loading={ingesting}
                      onClick={handleIngest}
                    >
                      立即增量入库
                    </Button>
                  </Space>
                }
              >
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={6}>
                    <Statistic title="文件总数" value={overview.files} />
                  </Col>
                  <Col span={6}>
                    <Statistic title="已入库向量文件" value={vectors.fileCount} />
                  </Col>
                  <Col span={6}>
                    <Statistic title="向量块总数" value={overview.chunks} />
                  </Col>
                  <Col span={6}>
                    <Statistic
                      title="待入库文件"
                      value={overview.pending}
                      valueStyle={{ color: overview.pending > 0 ? '#fa8c16' : undefined }}
                    />
                  </Col>
                </Row>

                {overview.pending > 0 ? (
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message={`当前有 ${overview.pending} 个文件尚未完成向量入库`}
                    action={
                      <Button size="small" type="primary" loading={ingesting} onClick={handleIngest}>
                        立即入库
                      </Button>
                    }
                  />
                ) : (
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message="全部文件均已完成向量入库"
                  />
                )}

                <Card size="small" title="实时入库进度">
                  {progress.running ? (
                    <>
                      <Descriptions column={2} size="small">
                        <Descriptions.Item label="阶段">
                          <Tag color="processing">{progress.stageText ?? progress.stage ?? 'running'}</Tag>
                        </Descriptions.Item>
                        <Descriptions.Item label="进度">
                          {progress.parsed ?? 0} / {progress.total ?? 0} 文件
                        </Descriptions.Item>
                        <Descriptions.Item label="当前文件" span={2}>
                          {progress.currentFile ?? progress.fileName ?? '—'}
                        </Descriptions.Item>
                      </Descriptions>
                      <Progress
                        percent={
                          progress.total
                            ? Math.round(((progress.parsed ?? 0) / progress.total) * 100)
                            : 0
                        }
                        status="active"
                      />
                    </>
                  ) : (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={progress.stageText ?? '当前没有正在进行的入库任务'}
                    />
                  )}
                </Card>
              </Card>
            ),
          },
        ]}
      />
    </div>
  );
}
