import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Popconfirm, Progress, Space, message } from 'antd';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import {
  activate,
  cleanup,
  getRebuildStatus,
  getStatus,
  rebuild,
  rollback,
  versionActivatedAt,
  versionChunkCount,
  versionCreatedAt,
  type RebuildStatus,
  type VersionItem,
  type VersionState,
  type VersionStatus,
} from '../../api/versionViz';
import { DataTable, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import RebuildModal from './components/RebuildModal';
import styles from './VersionPage.module.css';

/** 版本状态对应的语义色与文案 */
const STATUS_META: Record<VersionState, { tone: StatusTone; label: string }> = {
  building: { tone: 'info', label: '构建中' },
  active: { tone: 'success', label: '活跃' },
  retired: { tone: 'neutral', label: '已归档' },
  failed: { tone: 'error', label: '构建失败' },
};

/** 索引版本管理（桌面端）：版本总览 KPI、版本列表、重建 / 切换 / 回滚 / 清理 */
export default function VersionPage() {
  const [status, setStatus] = useState<VersionStatus | null>(null);
  const [loading, setLoading] = useState(false);

  // 重建索引弹窗
  const [rebuildOpen, setRebuildOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // 重建进度（轮询 rebuild/status）
  const [progress, setProgress] = useState<RebuildStatus | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setStatus(await getStatus());
    } catch (error) {
      message.error((error as Error).message || '加载版本状态失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // 重建期间每 2 秒轮询进度，结束后刷新版本列表
  useEffect(() => {
    if (!progress?.running) return;
    const timer = setInterval(async () => {
      try {
        const st = await getRebuildStatus();
        setProgress(st);
        if (!st.running) {
          message.success('索引重建完成，已刷新版本列表');
          load();
        }
      } catch {
        /* 轮询异常忽略，下一轮继续 */
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [progress?.running, load]);

  /** 触发重建索引（新版本） */
  const handleRebuild = async (version: string) => {
    setSubmitting(true);
    try {
      await rebuild(version.trim() || undefined);
      message.success('已触发重建，正在构建新版本索引…');
      setRebuildOpen(false);
      setProgress({ running: true, stageText: '构建中' });
      load();
    } catch (error) {
      message.error((error as Error).message || '触发重建失败');
    } finally {
      setSubmitting(false);
    }
  };

  /** 激活指定版本 */
  const handleActivate = async (version: string) => {
    try {
      await activate(version);
      message.success(`已激活版本 ${version}`);
      load();
    } catch (error) {
      message.error((error as Error).message || '激活版本失败');
    }
  };

  /** 回滚到上一版本 */
  const handleRollback = async () => {
    try {
      await rollback();
      message.success('已回滚到上一版本');
      load();
    } catch (error) {
      message.error((error as Error).message || '回滚失败');
    }
  };

  /** 清理（删除）指定版本 */
  const handleCleanup = async (version: string) => {
    try {
      await cleanup(version);
      message.success(`已清理版本 ${version}`);
      load();
    } catch (error) {
      message.error((error as Error).message || '清理版本失败');
    }
  };

  const versions = status?.versions ?? [];
  const activeVersion =
    status?.activeVersion ?? versions.find((item) => item.status === 'active')?.version ?? null;
  const total = status?.total ?? versions.length;
  const building = status?.building ?? versions.filter((item) => item.status === 'building').length;

  const columns: ColumnsType<VersionItem> = [
    { title: '版本号', dataIndex: 'version', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (value: VersionState) => {
        const meta = STATUS_META[value] ?? { tone: 'neutral', label: value };
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    {
      title: 'Chunk 数',
      key: 'chunks',
      width: 110,
      render: (_, record) => versionChunkCount(record) ?? '—',
    },
    {
      title: '创建时间',
      key: 'createdAt',
      width: 190,
      render: (_, record) => versionCreatedAt(record) || '—',
    },
    {
      title: '激活时间',
      key: 'activatedAt',
      width: 190,
      render: (_, record) => versionActivatedAt(record) || '—',
    },
    {
      title: '操作',
      width: 240,
      render: (_, record) => (
        <Space>
          <Button
            type="link"
            size="small"
            disabled={record.status === 'active' || record.status === 'building'}
            onClick={() => handleActivate(record.version)}
          >
            激活
          </Button>
          {record.status === 'active' ? (
            <Popconfirm
              title="确定回滚到上一版本？"
              description="将把活跃版本切回上一版本，当前版本保留"
              onConfirm={handleRollback}
            >
              <Button type="link" size="small">
                回滚
              </Button>
            </Popconfirm>
          ) : null}
          <Popconfirm
            title={`确定清理版本「${record.version}」？`}
            description="清理后该版本的索引将被删除，不可恢复"
            onConfirm={() => handleCleanup(record.version)}
          >
            <Button type="link" size="small" danger disabled={record.status === 'active'}>
              清理
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <PageContainer
      title="索引版本管理"
      description="查看索引版本、重建新版本、切换活跃版本与回滚。"
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>
            刷新
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setRebuildOpen(true)}>
            重建索引（新版本）
          </Button>
        </Space>
      }
    >
      <Alert
        type="info"
        showIcon
        className={styles.sectionGap}
        message="版本机制"
        description="新版本全量构建完成后原子切换，旧版本保留可回滚。"
      />

      <div className={styles.statGrid}>
        <StatCard label="当前活跃版本" value={activeVersion || '—'} />
        <StatCard label="版本总数" value={total} />
        <StatCard
          label="构建中数量"
          value={
            <span className={building > 0 ? styles.buildingActive : undefined}>{building}</span>
          }
        />
      </div>

      {progress?.running ? (
        <SectionCard title="重建进度" className={styles.sectionGap}>
          <Space direction="vertical" className={styles.fullWidth}>
            {progress.stageText || progress.stage ? (
              <StatusTag tone="info">{progress.stageText ?? progress.stage}</StatusTag>
            ) : null}
            <Progress
              percent={
                progress.total
                  ? Math.round(((progress.parsed ?? 0) / progress.total) * 100)
                  : undefined
              }
              status="active"
            />
          </Space>
        </SectionCard>
      ) : null}

      <SectionCard title="索引版本列表">
        <DataTable<VersionItem>
          rowKey="version"
          loading={loading}
          columns={columns}
          dataSource={versions}
          pagination={false}
          emptyText="暂无索引版本"
        />
      </SectionCard>

      <RebuildModal
        open={rebuildOpen}
        submitting={submitting}
        onClose={() => setRebuildOpen(false)}
        onConfirm={handleRebuild}
      />
    </PageContainer>
  );
}
