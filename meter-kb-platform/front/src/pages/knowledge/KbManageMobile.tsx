import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Modal,
  Popconfirm,
  Progress,
  Select,
  Space,
  Tabs,
  Upload,
  message,
} from 'antd';
import {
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
  UploadOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { adminKbApi, evalApi, fileApi, opsApi } from '../../api';
import type {
  DocumentChunks,
  FileItem,
  FileStatus,
  VectorFileItem,
  VectorStats,
} from '../../api/types';
import { useAuth } from '../../context/AuthContext';
import { formatBytes } from '../../lib/format';
import { DataTable, FilterBar, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import PreviewModal from './components/PreviewModal';
import ChunksModal from './components/ChunksModal';
import AddCaseModal from './components/AddCaseModal';
import styles from './KbManageMobile.module.css';

/** 文件状态对应的语义色与文案 */
const STATUS_META: Record<FileStatus, { tone: StatusTone; label: string }> = {
  PENDING: { tone: 'warning', label: '待审核' },
  APPROVED: { tone: 'info', label: '已通过' },
  INGESTED: { tone: 'success', label: '已入库' },
  REJECTED: { tone: 'error', label: '已驳回' },
};

/** 入库进度（AI 服务返回结构，仅声明用到字段） */
interface IngestProgress {
  running?: boolean;
  stage?: string;
  stageText?: string;
  parsed?: number;
  total?: number;
  currentFile?: string;
  fileName?: string;
}

/** 运维总览中 documents 段结构 */
interface OpsOverview {
  documents?: { files?: number; chunks?: number; pending?: number };
}

/**
 * 知识库（移动端）：
 *  - 我的文件：文件卡片列表，操作收进卡片底部
 *  - 全部文件 / 向量库 / 入库监控：仅管理员
 *  - 上传收进底部抽屉，筛选收进筛选抽屉（FilterBar 自动降级）
 */
export default function KbManageMobile() {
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
  const [progress, setProgress] = useState<IngestProgress>({});
  const [overview, setOverview] = useState<{ files: number; chunks: number; pending: number }>({
    files: 0,
    chunks: 0,
    pending: 0,
  });

  // 预览 / 加入用例 / 上传抽屉
  const [preview, setPreview] = useState<{ name: string; content: string } | null>(null);
  const [caseFile, setCaseFile] = useState<FileItem | null>(null);
  const [caseSubmitting, setCaseSubmitting] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);

  const chunkMap = useMemo(() => {
    const map: Record<string, number> = {};
    vectors.files.forEach((item) => {
      map[item.fileName] = item.chunks;
    });
    return map;
  }, [vectors.files]);

  const loadOverview = useCallback(async () => {
    try {
      const ov = (await opsApi.overview()) as OpsOverview;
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
      setProgress((await opsApi.ingestProgress()) as IngestProgress);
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
    } catch (error) {
      setChunkModal(null);
      message.error((error as Error).message || '加载索引结构失败');
    }
  };

  /** 重建索引：清空向量后按子母切块重新入库 */
  const handleRebuild = async () => {
    setRebuilding(true);
    try {
      await adminKbApi.rebuild();
      message.success('已触发重建，正在重新切块入库…');
      for (let i = 0; i < 300; i++) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        const st = await adminKbApi.ingestStatus();
        if (!st.running) break;
      }
      message.success('重建完成，检索已启用子母索引');
      loadVectors();
      loadFiles();
      loadOverview();
      loadProgress();
    } catch (error) {
      message.error((error as Error).message || '重建索引失败');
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
    } catch (error) {
      setPreview({ name: record.fileName, content: `预览失败：${(error as Error).message}` });
    }
  };

  /** 把文件加入评测用例：以该文件为期望召回文档，生成一条回归用例 */
  const handleAddCase = async (payload: { question: string; group: string; answer: string }) => {
    if (!caseFile) return;
    if (!payload.question.trim()) {
      message.warning('请填写用例问题');
      return;
    }
    setCaseSubmitting(true);
    try {
      await evalApi.createCase({
        question: payload.question.trim(),
        groupName: payload.group || '通用',
        expectedAnswer: payload.answer.trim() || undefined,
        expectedDocs: caseFile.fileName,
        enabled: 1,
        source: 'manual',
      });
      message.success('已加入评测用例，可在「评测中心 → 用例集」查看');
      setCaseFile(null);
    } catch (error) {
      message.error((error as Error).message || '加入评测用例失败');
    } finally {
      setCaseSubmitting(false);
    }
  };

  const renderVectorCell = (record: FileItem) => {
    const chunks = record.chunks ?? chunkMap[record.fileName] ?? 0;
    return chunks > 0 ? (
      <StatusTag tone="success">{chunks} 块</StatusTag>
    ) : (
      <StatusTag tone="error">未入库</StatusTag>
    );
  };

  /** 移动端文件卡：文件名 + 状态 + 大小 / 上传时间 */
  const renderFileCard = (record: FileItem) => (
    <>
      <div className={styles.cardHeader}>
        <div className={styles.cardTitle}>{record.fileName}</div>
        <StatusTag tone={STATUS_META[record.status]?.tone ?? 'neutral'}>
          {STATUS_META[record.status]?.label ?? record.status}
        </StatusTag>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>大小</div>
          <div className={styles.fieldValue}>{formatBytes(record.fileSize)}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>上传时间</div>
          <div className={styles.fieldValue}>{record.createTime}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>文件入库</div>
          <div className={styles.fieldValue}>
            {record.ingested === 1 ? '已入库' : '未入库'}
          </div>
        </div>
        <div>
          <div className={styles.fieldLabel}>向量入库</div>
          <div className={styles.fieldValue}>{renderVectorCell(record)}</div>
        </div>
      </div>
    </>
  );

  /** 移动端文件卡底部操作 */
  const renderFileActions = (record: FileItem) => (
    <Space size={4} wrap>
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
      {isAdmin ? (
        <Button
          type="link"
          size="small"
          icon={<ExperimentOutlined />}
          onClick={() => setCaseFile(record)}
        >
          加入用例
        </Button>
      ) : null}
      <Popconfirm title="确定删除该文件？" onConfirm={() => handleDeleteMine(record.id)}>
        <Button type="link" size="small" danger icon={<DeleteOutlined />}>
          删除
        </Button>
      </Popconfirm>
    </Space>
  );

  /** 移动端全部文件卡（管理员）：额外展示上传人 */
  const renderAdminCard = (record: FileItem) => (
    <>
      <div className={styles.cardHeader}>
        <div className={styles.cardTitle}>{record.fileName}</div>
        <StatusTag tone={STATUS_META[record.status]?.tone ?? 'neutral'}>
          {STATUS_META[record.status]?.label ?? record.status}
        </StatusTag>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>上传人</div>
          <div className={styles.fieldValue}>{record.uploaderName || '系统同步'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>大小</div>
          <div className={styles.fieldValue}>{formatBytes(record.fileSize)}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>上传时间</div>
          <div className={styles.fieldValue}>{record.createTime}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>向量入库</div>
          <div className={styles.fieldValue}>{renderVectorCell(record)}</div>
        </div>
      </div>
    </>
  );

  const renderAdminActions = (record: FileItem) => (
    <Space size={4} wrap>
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
  );

  /** 移动端向量文件卡 */
  const renderVectorCard = (record: VectorFileItem) => (
    <>
      <div className={styles.cardHeader}>
        <div className={styles.cardTitle}>{record.fileName}</div>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>子块数</div>
          <div className={styles.fieldValue}>{record.chunks}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>母块数</div>
          <div className={styles.fieldValue}>{record.parentCount ?? 0}</div>
        </div>
      </div>
    </>
  );

  const renderVectorActions = (record: VectorFileItem) => (
    <Space size={4} wrap>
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
  );

  const statusFilter = (
    value: string | undefined,
    onChange: (value: string | undefined) => void,
  ) => (
    <Select
      allowClear
      placeholder="全部状态"
      className={styles.filterSelect}
      value={value}
      onChange={onChange}
      options={Object.entries(STATUS_META).map(([key, meta]) => ({ value: key, label: meta.label }))}
    />
  );

  const myColumns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName' },
    { title: '状态', dataIndex: 'status' },
    { title: '大小', dataIndex: 'fileSize' },
    { title: '上传时间', dataIndex: 'createTime' },
  ];

  const vectorColumns: ColumnsType<VectorFileItem> = [
    { title: '文件名', dataIndex: 'fileName' },
    { title: '子块数', dataIndex: 'chunks' },
    { title: '母块数', dataIndex: 'parentCount' },
  ];

  const tabItems = [
    {
      key: 'mine',
      label: '我的文件',
      children: (
        <SectionCard title="我的文件">
          <div className={styles.sectionGap}>
            <FilterBar
              renderFields={() =>
                statusFilter(myStatus, (value) => {
                  setMyStatus(value);
                  setMyPage(1);
                })
              }
              onSearch={loadMyFiles}
              onReset={() => {
                setMyStatus(undefined);
                setMyPage(1);
              }}
            />
          </div>
          <DataTable<FileItem>
            rowKey="id"
            loading={myLoading}
            columns={myColumns}
            dataSource={myRecords}
            renderMobileCard={renderFileCard}
            mobileActions={renderFileActions}
            emptyText="暂无文件，点击右上角「上传文件」添加"
            pagination={{
              current: myPage,
              pageSize: mySize,
              total: myTotal,
              showSizeChanger: true,
              showTotal: (count) => `共 ${count} 条`,
              onChange: (nextPage, nextSize) => {
                setMyPage(nextPage);
                setMySize(nextSize);
              },
            }}
          />
        </SectionCard>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: 'all',
            label: '全部文件',
            children: (
              <SectionCard
                title="全部知识库文件"
                extra={
                  <Space>
                    <Button icon={<SyncOutlined />} loading={syncing} onClick={handleSyncFiles}>
                      同步存量
                    </Button>
                    <Button
                      type="primary"
                      icon={ingesting ? <ReloadOutlined spin /> : <InboxOutlined />}
                      loading={ingesting}
                      onClick={handleIngest}
                    >
                      {ingesting ? '入库中…' : '增量入库'}
                    </Button>
                  </Space>
                }
              >
                <div className={styles.sectionGap}>
                  <FilterBar
                    renderFields={() =>
                      statusFilter(status, (value) => {
                        setStatus(value);
                        setPage(1);
                      })
                    }
                    onSearch={loadFiles}
                    onReset={() => {
                      setStatus(undefined);
                      setPage(1);
                    }}
                  />
                </div>
                <DataTable<FileItem>
                  rowKey="id"
                  loading={filesLoading}
                  columns={myColumns}
                  dataSource={records}
                  renderMobileCard={renderAdminCard}
                  mobileActions={renderAdminActions}
                  emptyText="暂无文件"
                  pagination={{
                    current: page,
                    pageSize: size,
                    total,
                    showSizeChanger: true,
                    showTotal: (count) => `共 ${count} 条`,
                    onChange: (nextPage, nextSize) => {
                      setPage(nextPage);
                      setSize(nextSize);
                    },
                  }}
                />
              </SectionCard>
            ),
          },
          {
            key: 'vectors',
            label: '向量库',
            children: (
              <SectionCard title="向量库">
                <div className={styles.statGrid}>
                  <StatCard label="向量文件数" value={vectors.fileCount} loading={vectorLoading} />
                  <StatCard label="子块总数" value={vectors.chunkCount} loading={vectorLoading} />
                  <StatCard label="母块总数" value={vectors.parentCount ?? 0} loading={vectorLoading} />
                  <div className={styles.dangerPanel}>
                    <div className={styles.dangerTitle}>危险操作</div>
                    <div className={styles.dangerActions}>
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
                  </div>
                </div>
                <DataTable<VectorFileItem>
                  rowKey="fileName"
                  loading={vectorLoading}
                  columns={vectorColumns}
                  dataSource={vectors.files}
                  renderMobileCard={renderVectorCard}
                  mobileActions={renderVectorActions}
                  emptyText="向量库为空"
                  pagination={{ pageSize: 10, showTotal: (count) => `共 ${count} 个文件` }}
                />
              </SectionCard>
            ),
          },
          {
            key: 'monitor',
            label: (
              <Space>
                入库监控
                {overview.pending > 0 ? <Badge count={overview.pending} size="small" /> : null}
              </Space>
            ),
            children: (
              <SectionCard
                title={
                  <Space>
                    <DashboardOutlined />
                    <span>文件 / 向量入库监控</span>
                  </Space>
                }
                extra={
                  <Button
                    size="small"
                    icon={<ReloadOutlined />}
                    onClick={() => {
                      loadOverview();
                      loadProgress();
                    }}
                  >
                    刷新
                  </Button>
                }
              >
                <div className={styles.statGrid}>
                  <StatCard label="文件总数" value={overview.files} />
                  <StatCard label="已入库向量文件" value={vectors.fileCount} />
                  <StatCard label="向量块总数" value={overview.chunks} />
                  <StatCard
                    label="待入库文件"
                    value={
                      <span className={overview.pending > 0 ? styles.pendingActive : undefined}>
                        {overview.pending}
                      </span>
                    }
                  />
                </div>

                {overview.pending > 0 ? (
                  <Alert
                    type="warning"
                    showIcon
                    className={styles.sectionGap}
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
                    className={styles.sectionGap}
                    message="全部文件均已完成向量入库"
                  />
                )}

                <SectionCard title="实时入库进度">
                  {progress.running ? (
                    <>
                      <Descriptions column={1} size="small">
                        <Descriptions.Item label="阶段">
                          <StatusTag tone="info">
                            {progress.stageText ?? progress.stage ?? 'running'}
                          </StatusTag>
                        </Descriptions.Item>
                        <Descriptions.Item label="进度">
                          {progress.parsed ?? 0} / {progress.total ?? 0} 文件
                        </Descriptions.Item>
                        <Descriptions.Item label="当前文件">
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
                </SectionCard>
              </SectionCard>
            ),
          },
        ]
      : []),
  ];

  return (
    <PageContainer
      title="知识库"
      description="统一的文件与向量入口：上传文件走增量入库，只灌入向量库中不存在的文件。"
      extra={
        <Button type="primary" icon={<UploadOutlined />} onClick={() => setUploadOpen(true)}>
          上传文件
        </Button>
      }
    >
      <Tabs items={tabItems} />

      <Drawer
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        placement="bottom"
        height="auto"
        title="上传文件"
        styles={{ body: { padding: 16 } }}
        destroyOnClose
      >
        <div className={styles.drawerBody}>
          <Upload.Dragger
            accept=".docx,.pdf,.txt,.md,.xlsx,.xls,.pptx,.csv"
            showUploadList={false}
            customRequest={async ({ file, onSuccess, onError }) => {
              try {
                await fileApi.upload(file as File);
                message.success('上传成功，等待审核');
                onSuccess?.({});
                setUploadOpen(false);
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
              支持 .docx / .pdf / .txt / .md / .xlsx / .xls / .pptx / .csv
            </p>
          </Upload.Dragger>
        </div>
      </Drawer>

      <PreviewModal
        open={!!preview}
        name={preview?.name ?? ''}
        content={preview?.content ?? ''}
        onClose={() => setPreview(null)}
      />

      <ChunksModal
        open={!!chunkModal}
        name={chunkModal?.name ?? ''}
        loading={chunkModal?.loading ?? false}
        data={chunkModal?.data ?? null}
        onClose={() => setChunkModal(null)}
      />

      <AddCaseModal
        file={caseFile}
        submitting={caseSubmitting}
        onClose={() => setCaseFile(null)}
        onSubmit={handleAddCase}
      />
    </PageContainer>
  );
}
