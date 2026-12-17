import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AuditOutlined,
  BellOutlined,
  CheckCircleOutlined,
  CloudUploadOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  GoldOutlined,
} from '@ant-design/icons';
import { Badge, Dropdown, Empty, List, Space, Tag, Typography } from 'antd';
import { evalApi, opsApi, statsApi } from '../api';
import { useAuth } from '../context/AuthContext';

interface Notice {
  key: string;
  icon: React.ReactNode;
  color: string;
  title: string;
  path: string;
}

/**
 * 全局通知中心：聚合待审核、待入库、入库中、评测中、Token 配额告警。
 */
export default function NotificationBell() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isAdmin = user?.role === 'ADMIN';
  const [notices, setNotices] = useState<Notice[]>([]);

  const load = useCallback(async () => {
    const result: Notice[] = [];
    try {
      const [stats, progress] = await Promise.all([
        statsApi.get().catch(() => null),
        opsApi.ingestProgress().catch(() => ({}) as Record<string, any>),
      ]);
      if (stats) {
        if (isAdmin && stats.pendingCount > 0) {
          result.push({
            key: 'audit',
            icon: <AuditOutlined />,
            color: 'orange',
            title: `${stats.pendingCount} 个文件待审核`,
            path: '/audit',
          });
        }
        const pending = stats.overview?.documents?.pending ?? 0;
        if (isAdmin && pending > 0) {
          result.push({
            key: 'pending',
            icon: <DatabaseOutlined />,
            color: 'orange',
            title: `${pending} 个文件待入库`,
            path: '/kb',
          });
        }
        if (progress?.running) {
          result.push({
            key: 'ingest',
            icon: <CloudUploadOutlined />,
            color: 'blue',
            title: `正在入库 ${progress.parsed ?? 0}/${progress.total ?? 0}`,
            path: '/ops',
          });
        }
        const q = stats.quota;
        if (q && q.quota > 0 && q.remaining / q.quota < 0.1) {
          result.push({
            key: 'quota',
            icon: <GoldOutlined />,
            color: 'red',
            title: `Token 配额剩余不足 10%（${q.remaining}）`,
            path: '/token',
          });
        }
      }
      if (isAdmin) {
        const runs = await evalApi
          .runs({ page: 1, size: 5 })
          .catch(() => null);
        if (runs?.records?.some((r) => r.status === 'RUNNING')) {
          result.push({
            key: 'eval',
            icon: <ExperimentOutlined />,
            color: 'processing',
            title: '有评测批次正在执行',
            path: '/eval-dashboard',
          });
        }
      }
    } catch {
      /* 忽略 */
    }
    setNotices(result);
  }, [isAdmin]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
  }, [load]);

  const panel = (
    <div style={{ width: 320, background: '#fff', borderRadius: 8, boxShadow: '0 6px 16px rgba(0,0,0,.12)' }}>
      <div
        style={{
          padding: '12px 16px',
          borderBottom: '1px solid #f0f0f0',
          fontWeight: 600,
        }}
      >
        通知中心
      </div>
      {notices.length === 0 ? (
        <div style={{ padding: 24 }}>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <Space>
                <CheckCircleOutlined style={{ color: '#52c41a' }} />
                暂无待办
              </Space>
            }
          />
        </div>
      ) : (
        <List
          style={{ maxHeight: 360, overflow: 'auto' }}
          dataSource={notices}
          renderItem={(n) => (
            <List.Item
              style={{ padding: '10px 16px', cursor: 'pointer' }}
              onClick={() => {
                navigate(n.path);
              }}
            >
              <Space>
                <Tag color={n.color} icon={n.icon}>
                  {n.title}
                </Tag>
              </Space>
            </List.Item>
          )}
        />
      )}
      <Typography.Text type="secondary" style={{ display: 'block', padding: '8px 16px', fontSize: 12 }}>
        每 15 秒自动刷新
      </Typography.Text>
    </div>
  );

  return (
    <Dropdown dropdownRender={() => panel} trigger={['click']}>
      <Badge count={notices.length} size="small" offset={[-4, 4]}>
        <BellOutlined style={{ fontSize: 16, cursor: 'pointer', padding: '0 8px' }} />
      </Badge>
    </Dropdown>
  );
}
