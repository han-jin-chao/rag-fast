import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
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
  Upload,
  message,
} from 'antd';
import {
  CheckCircleOutlined,
  ClearOutlined,
  CloudUploadOutlined,
  ClusterOutlined,
  DashboardOutlined,
  DeleteOutlined,
  DownloadOutlined,
  ExperimentOutlined,
  EyeOutlined,
  InboxOutlined,
  ReloadOutlined,
  SyncOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { adminKbApi, evalApi, fileApi, opsApi } from '../api';
import type { DocumentChunks, FileItem, FileStatus, VectorFileItem, VectorStats } from '../api/types';
import { useAuth } from '../context/AuthContext';

/** 文件状态对应的 Tag 颜色与文案 */
const STATUS_META: Record<FileStatus, { color: string; label: string }> = {
  PENDING: { color: 'orange', label: '待审核' },
  APPROVED: { color: 'blue', label: '已通过' },
  INGESTED: { color: 'green', label: '已入库' },
  REJECTED: { color: 'red', label: '已驳回' },
};

/** 评测分组预设（与后端内置口径一致，供「加入评测用例」快速选择） */
const EVAL_GROUP_PRESETS = ['故障类', '协议类', '校准规范类', '安全合规类', '通用'];

/** 格式化文件大小 */
function formatSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(2)} MB`;
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${size} B`;
}

/**
 * 知识库（原「文件管理」与「知识库管理」合并）：
 *  - 我的文件：所有用户可上传、预览、下载、删除，并加入评测用例
 *  - 全部文件 / 向量库 / 入库监控：仅管理员
 */
export default function KbManage() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  // 我的文件状态
  const [myRecords, setMyRecords] = useState<FileItem[]>([]);
  const [myTotal, setMyTotal] = useState(0);
  const [myPage, setMyPage] = useState(1);
  const [mySize, setMySize] = useState(10);
  const [myStatus, setMyStatus] = useState<string | undefined>(undefined);
  const [myLoading, setMyLoading] = useState(false);

  // 全部文件状态（管理员）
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

  // 子母索引结构可视化
  const [chunkModal, setChunkModal] = useState<{
    name: string;
    loading: boolean;
    data: DocumentChunks | null;
  } | null>(null);
  const [rebuilding, setRebuilding] = useState(false);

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

  // 预览 / 加入用例
  const [preview, setPreview] = useState<{ name: string; content: string } | null>(null);
  const [caseFile, setCaseFile] = useState<FileItem | null>(null);
  const [caseQuestion, setCaseQuestion] = useState('');
  const [caseGroup, setCaseGroup] = useState('通用');
  const [caseAnswer, setCaseAnswer] = useState('');
  const [caseSubmitting, setCaseSubmitting] = useState(false);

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

  const loadMyFiles = useCallback(async () => {
    setMyLoading(true);
    try {
      const data = await fileApi.list({ status: myStatus, page: myPage, size: mySize });
      setMyRecords(data.records);
      setMyTotal(data.total);
    } finally {
      setMyLoading(false);
    }
  }, [myStatus, myPage, mySize]);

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
    loadMyFiles();
  }, [loadMyFiles]);

  useEffect(() => {
    if (isAdmin) {
      loadFiles();
      loadVectors();
    }
  }, [isAdmin, loadFiles, loadVectors]);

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
      loadMyFiles();
      if (isAdmin) {
        loadFiles();
        loadVectors();
      }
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

  /** 删除我的文件（后端仅允许本人或管理员） */
  const handleDeleteMine = async (id: number) => {
    await fileApi.remove(id);
    message.success('删除成功');
    loadMyFiles();
    if (isAdmin) loadVectors();
  };

  /** 删除文件（含向量与物理文件，管理端） */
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

  /** 查看某文件的子母索引结构（母块 → 子块） */
  const handleChunks = async (fileName: string) => {
    setChunkModal({ name: fileName, loading: true, data: null });
    try {
      const data = await adminKbApi.documentChunks(fileName);
      setChunkModal({ name: fileName, loading: false, data });
    } catch (e) {
      setChunkModal(null);
      message.error((e as Error).message || '加载索引结构失败');
    }
  };

  /** 重建索引：清空向量后按子母切块重新入库 */
  const handleRebuild = async () => {
    setRebuilding(true);
    try {
      await adminKbApi.rebuild();
      message.success('已触发重建，正在重新切块入库…');
      for (let i = 0; i < 300; i++) {
        await new Promise((r) => setTimeout(r, 2000));
        const st = await adminKbApi.ingestStatus();
        if (!st.running) break;
      }
      message.success('重建完成，检索已启用子母索引');
      loadVectors();
      loadFiles();
      loadOverview();
      loadProgress();
    } catch (e) {
      message.error((e as Error).message || '重建索引失败');
    } finally {
      setRebuilding(false);
    }
  };

  /** 预览文件全文 */
  const handlePreview = async (record: FileItem) => {
    setPreview({ name: record.fileName, content: '加载中…' });
    try {
      const data = await fileApi.content(record.id);
      setPreview({ name: data.fileName, content: data.content || '（无法解析为文本）' });
    } catch (e) {
      setPreview({ name: record.fileName, content: `预览失败：${(e as Error).message}` });
    }
  };

  /** 把文件加入评测用例：以该文件为期望召回文档，生成一条回归用例 */
  const handleAddCase = async () => {
    if (!caseFile) return;
    if (!caseQuestion.trim()) {
      message.warning('请填写用例问题');
      return;
    }
    setCaseSubmitting(true);
    try {
      await evalApi.createCase({
        question: caseQuestion.trim(),
        groupName: caseGroup || '通用',
        expectedAnswer: caseAnswer.trim() || undefined,
        expectedDocs: caseFile.fileName,
        enabled: 1,
        source: 'manual',
      });
      message.success('已加入评测用例，可在「评测中心 → 用例集」查看');
      setCaseFile(null);
      setCaseQuestion('');
      setCaseAnswer('');
    } catch (e) {
      message.error((e as Error).message || '加入评测用例失败');
    } finally {
      setCaseSubmitting(false);
    }
  };

  /** 向量入库状态列 */
  const renderVectorCell = (record: FileItem) => {
    const chunks = record.chunks ?? chunkMap[record.fileName] ?? 0;
    return chunks > 0 ? (
      <Tag color="green" icon={<CheckCircleOutlined />}>
        {chunks} 块
      </Tag>
    ) : (
      <Tag color="red" icon={<WarningOutlined />}>
        未入库
      </Tag>
    );
  };

  const statusColumn: ColumnsType<FileItem>[number] = {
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
  };

  const myColumns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    {
      title: '大小',
      dataIndex: 'fileSize',
      width: 110,
      render: (value: number) => formatSize(value),
    },
    statusColumn,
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
      render: (_, record) => renderVectorCell(record),
    },
    { title: '上传时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 240,
      render: (_, record) => (
        <Space>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => handlePreview(record)}>
            预览
          </Button>
          <Button
            type="link"
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => fileApi.download(record.id, record.fileName)}
          >
            下载
          </Button>
          {isAdmin && (
            <Button
              type="link"
              size="small"
              icon={<ExperimentOutlined />}
              onClick={() => {
                setCaseFile(record);
                setCaseQuestion(`关于《${record.fileName}》的关键内容`);
                setCaseGroup('通用');
                setCaseAnswer('');
              }}
            >
              加入用例
            </Button>
          )}
          <Popconfirm
            title="确定删除该文件？"
            onConfirm={() => handleDeleteMine(record.id)}
          >
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const adminColumns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    { title: '上传人', dataIndex: 'uploaderName', width: 120, render: (v: string) => v || '系统同步' },
    {
      title: '大小',
      dataIndex: 'fileSize',
      width: 110,
      render: (value: number) => formatSize(value),
    },
    statusColumn,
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
      render: (_, record) => renderVectorCell(record),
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
    { title: '子块数', dataIndex: 'chunks', width: 100 },
    { title: '母块数', dataIndex: 'parentCount', width: 100, render: (v: number) => v ?? 0 },
    {
      title: '操作',
      width: 210,
      render: (_, record) => (
        <Space>
          <Button
            type="link"
            size="small"
            icon={<ClusterOutlined />}
            onClick={() => handleChunks(record.fileName)}
          >
            索引结构
          </Button>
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
          <Card style={{ marginBottom: 16 }}>
            <Upload.Dragger
              accept=".docx,.pdf,.txt,.md,.xlsx,.xls,.pptx,.csv"
              showUploadList={false}
              customRequest={async ({ file, onSuccess, onError }) => {
                try {
                  await fileApi.upload(file as File);
                  message.success('上传成功，等待审核');
                  onSuccess?.({});
                  loadMyFiles();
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
                上传后等待审核并入库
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
                  value={myStatus}
                  onChange={(value) => {
                    setMyStatus(value);
                    setMyPage(1);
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
              loading={myLoading}
              columns={myColumns}
              dataSource={myRecords}
              pagination={{
                current: myPage,
                pageSize: mySize,
                total: myTotal,
                showSizeChanger: true,
                showTotal: (t) => `共 ${t} 条`,
                onChange: (p, s) => {
                  setMyPage(p);
                  setMySize(s);
                },
              }}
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
                      <Button icon={<SyncOutlined />} loading={syncing} onClick={handleSyncFiles}>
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
                  columns={adminColumns}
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
                  <Col span={6}>
                    <Statistic title="向量文件数" value={vectors.fileCount} loading={vectorLoading} />
                  </Col>
                  <Col span={6}>
                    <Statistic title="子块总数" value={vectors.chunkCount} loading={vectorLoading} />
                  </Col>
                  <Col span={6}>
                    <Statistic title="母块总数" value={vectors.parentCount ?? 0} loading={vectorLoading} />
                  </Col>
                  <Col span={6}>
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
                        <Button
                          icon={<ClusterOutlined />}
                          loading={rebuilding}
                          onClick={() =>
                            Modal.confirm({
                              title: '重建索引？',
                              content:
                                '将清空全部向量并按「子母切块」重新入库：检索仍命中子块，对话时改用更大范围的母块上下文。',
                              okText: '确认重建',
                              cancelText: '取消',
                              onOk: handleRebuild,
                            })
                          }
                        >
                          重建索引（子母切块）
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
        ]
      : []),
  ];

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" size={4}>
          <Typography.Text strong style={{ fontSize: 16 }}>
            知识库
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            统一的文件与向量入口：上传文件走增量入库，只灌入向量库中不存在的文件；
            管理员可查看全部文件、向量库与入库监控。
          </Typography.Text>
        </Space>
      </Card>

      <Tabs items={tabItems} />

      {/* 子母索引结构（母块 → 子块） */}
      <Modal
        open={!!chunkModal}
        title={`子母索引结构：${chunkModal?.name ?? ''}`}
        footer={null}
        width={860}
        onCancel={() => setChunkModal(null)}
      >
        {chunkModal?.loading ? (
          <div style={{ padding: '24px 0', textAlign: 'center' }}>加载中…</div>
        ) : (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Alert
              type="info"
              showIcon
              message="检索命中「子块」，对话时把所属「母块」（更大上下文）喂给模型"
              description={`共 ${chunkModal?.data?.parents.length ?? 0} 个母块 / ${chunkModal?.data?.childCount ?? 0} 个子块`}
            />
            <div style={{ maxHeight: '56vh', overflow: 'auto' }}>
              {chunkModal?.data?.parents.map((p, pi) => (
                <Card
                  key={p.parentId}
                  size="small"
                  style={{ marginBottom: 12 }}
                  title={
                    <Space>
                      <Tag color="purple">母块 {pi + 1}</Tag>
                      <span style={{ fontWeight: 'normal', color: '#8c8c8c', fontSize: 12 }}>
                        {p.children.length} 个子块
                      </span>
                    </Space>
                  }
                >
                  <pre
                    style={{
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      background: '#f7f8fa',
                      padding: 12,
                      borderRadius: 6,
                      margin: 0,
                      fontSize: 12,
                      maxHeight: 220,
                      overflow: 'auto',
                    }}
                  >
                    {p.text}
                  </pre>
                  <div style={{ marginTop: 8 }}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      子块：
                    </Typography.Text>
                    <Space size={4} wrap style={{ marginTop: 4 }}>
                      {p.children.map((c) => (
                        <Tooltip key={c.id} title={c.text}>
                          <Tag style={{ cursor: 'pointer' }}>
                            #{c.index + 1}
                          </Tag>
                        </Tooltip>
                      ))}
                    </Space>
                  </div>
                </Card>
              ))}
              {(chunkModal?.data?.parents.length ?? 0) === 0 ? (
                <Empty description="该文件尚未生成子母索引，请点击「重建索引」" />
              ) : null}
            </div>
          </Space>
        )}
      </Modal>

      {/* 文件预览 */}
      <Modal
        open={!!preview}
        title={preview?.name ?? ''}
        footer={null}
        width={720}
        onCancel={() => setPreview(null)}
      >
        <pre
          style={{
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
            maxHeight: '60vh',
            overflow: 'auto',
            background: '#f7f8fa',
            padding: 16,
            borderRadius: 8,
            margin: 0,
            fontFamily: 'Consolas, "Courier New", "Microsoft YaHei", Monaco, monospace',
          }}
        >
          {preview?.content || '（无内容）'}
        </pre>
      </Modal>

      {/* 加入评测用例 */}
      <Modal
        open={!!caseFile}
        title="加入评测用例"
        onCancel={() => setCaseFile(null)}
        onOk={handleAddCase}
        confirmLoading={caseSubmitting}
        okText="加入用例"
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            期望召回文档：<Typography.Text strong>{caseFile?.fileName}</Typography.Text>
            （用例将归属「评测中心 → 用例集」，可作为该文档的回归基线）
          </Typography.Text>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>用例问题</Typography.Text>
            <Input
              value={caseQuestion}
              onChange={(e) => setCaseQuestion(e.target.value)}
              style={{ marginTop: 4 }}
            />
          </div>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>归属分组</Typography.Text>
            <Input
              value={caseGroup}
              onChange={(e) => setCaseGroup(e.target.value)}
              style={{ marginTop: 4 }}
            />
            <Space size={6} style={{ marginTop: 6 }} wrap>
              {EVAL_GROUP_PRESETS.map((g) => (
                <Button key={g} size="small" type={caseGroup === g ? 'primary' : 'default'} onClick={() => setCaseGroup(g)}>
                  {g}
                </Button>
              ))}
            </Space>
          </div>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>预期标准答案（可选）</Typography.Text>
            <Input.TextArea
              value={caseAnswer}
              onChange={(e) => setCaseAnswer(e.target.value)}
              autoSize={{ minRows: 2, maxRows: 5 }}
              style={{ marginTop: 4 }}
            />
          </div>
        </Space>
      </Modal>
    </div>
  );
}
