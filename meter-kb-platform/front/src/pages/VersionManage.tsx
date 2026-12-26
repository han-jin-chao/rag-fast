import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Input,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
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
} from '../api/versionViz';

/** 版本状态对应的 Tag 颜色与文案 */
const STATUS_META: Record<VersionState, { color: string; label: string }> = {
  building: { color: 'processing', label: '构建中' },
  active: { color: 'success', label: '活跃' },
  retired: { color: 'default', label: '已归档' },
  failed: { color: 'error', label: '构建失败' },
};

/** 索引版本管理：版本总览 KPI、版本列表、重建/切换/回滚/清理 */
export default function VersionManagePage() {
  const [status, setStatus] = useState<VersionStatus | null>(null);
  const [loading, setLoading] = useState(false);

  // 重建索引弹窗
  const [rebuildOpen, setRebuildOpen] = useState(false);
  const [newVersion, setNewVersion] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // 重建进度（轮询 rebuild/status）
  const [progress, setProgress] = useState<RebuildStatus | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setStatus(await getStatus());
    } catch (e) {
      message.error((e as Error).message || '加载版本状态失败');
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
  const handleRebuild = async () => {
    setSubmitting(true);
    try {
      await rebuild(newVersion.trim() || undefined);
      message.success('已触发重建，正在构建新版本索引…');
      setRebuildOpen(false);
      setNewVersion('');
      setProgress({ running: true, stageText: '构建中' });
      load();
    } catch (e) {
      message.error((e as Error).message || '触发重建失败');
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
    } catch (e) {
      message.error((e as Error).message || '激活版本失败');
    }
  };

  /** 回滚到上一版本 */
  const handleRollback = async () => {
    try {
      await rollback();
      message.success('已回滚到上一版本');
      load();
    } catch (e) {
      message.error((e as Error).message || '回滚失败');
    }
  };

  /** 清理（删除）指定版本 */
  const handleCleanup = async (version: string) => {
    try {
      await cleanup(version);
      message.success(`已清理版本 ${version}`);
      load();
    } catch (e) {
      message.error((e as Error).message || '清理版本失败');
    }
  };

  const versions = status?.versions ?? [];
  const activeVersion =
    status?.activeVersion ?? versions.find((v) => v.status === 'active')?.version ?? null;
  const total = status?.total ?? versions.length;
  const building = status?.building ?? versions.filter((v) => v.status === 'building').length;

  const columns: ColumnsType<VersionItem> = [
    { title: '版本号', dataIndex: 'version', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (value: VersionState) => {
        const meta = STATUS_META[value] ?? { color: 'default', label: value };
        return <Tag color={meta.color}>{meta.label}</Tag>;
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
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" size={4}>
          <Typography.Text strong style={{ fontSize: 16 }}>
            索引版本管理
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            查看索引版本、重建新版本、切换活跃版本与回滚。
          </Typography.Text>
        </Space>
      </Card>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="版本机制"
        description="新版本全量构建完成后原子切换，旧版本保留可回滚。"
      />

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={8}>
          <Card>
            <Statistic title="当前活跃版本" value={activeVersion || '—'} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic title="版本总数" value={total} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic
              title="构建中数量"
              value={building}
              valueStyle={{ color: building > 0 ? '#1677ff' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      {progress?.running ? (
        <Card size="small" title="重建进度" style={{ marginBottom: 16 }}>
          <Space direction="vertical" style={{ width: '100%' }}>
            {progress.stageText || progress.stage ? (
              <Tag color="processing">{progress.stageText ?? progress.stage}</Tag>
            ) : null}
            <Progress
              percent={
                progress.total ? Math.round(((progress.parsed ?? 0) / progress.total) * 100) : undefined
              }
              status="active"
            />
          </Space>
        </Card>
      ) : null}

      <Card
        title="索引版本列表"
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
        <Table
          rowKey="version"
          loading={loading}
          columns={columns}
          dataSource={versions}
          pagination={false}
          locale={{ emptyText: '暂无索引版本' }}
        />
      </Card>

      <Modal
        title="重建索引（新版本）"
        open={rebuildOpen}
        onCancel={() => setRebuildOpen(false)}
        onOk={handleRebuild}
        confirmLoading={submitting}
        okText="开始重建"
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            新版本将全量构建索引，完成后原子切换为活跃版本，旧版本保留可回滚。
          </Typography.Text>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>版本号（可选）</Typography.Text>
            <Input
              value={newVersion}
              onChange={(e) => setNewVersion(e.target.value)}
              placeholder="留空则自动生成版本号"
              style={{ marginTop: 4 }}
            />
          </div>
        </Space>
      </Modal>
    </div>
  );
}