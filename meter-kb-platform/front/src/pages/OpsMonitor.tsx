import { useEffect, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Progress,
  Row,
  Space,
  Statistic,
  Steps,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { opsApi } from '../api';

/** 组件健康状态 */
interface ComponentItem {
  name: string;
  status: 'up' | 'down' | 'degraded' | string;
  latencyMs: number | null;
  detail: string;
}

const STATUS_META: Record<string, { color: string; label: string }> = {
  up: { color: '#52c41a', label: '正常' },
  down: { color: '#ff4d4f', label: '不可用' },
  degraded: { color: '#fa8c16', label: '降级' },
};

const OVERALL_META: Record<string, { color: string; label: string }> = {
  healthy: { color: 'green', label: '整体健康' },
  degraded: { color: 'orange', label: '部分降级' },
  down: { color: 'red', label: '存在故障' },
};

/** 运维监控：健康检查 / 入库进度 / 平台总览，每 3 秒轮询 */
export default function OpsMonitor() {
  const [health, setHealth] = useState<Record<string, any> | null>(null);
  const [progress, setProgress] = useState<Record<string, any> | null>(null);
  const [overview, setOverview] = useState<Record<string, any> | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const [h, p, o] = await Promise.all([
          opsApi.health(),
          opsApi.ingestProgress(),
          opsApi.overview(),
        ]);
        if (cancelled) return;
        setHealth(h);
        setProgress(p);
        setOverview(o);
      } catch {
        // 拦截器已提示；下一轮继续尝试
      }
    };

    tick();
    timer = window.setInterval(tick, 3000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  const overallMeta = OVERALL_META[health?.overall || 'healthy'] || OVERALL_META.healthy;

  /** 入库阶段映射到 Steps 索引与状态 */
  const stageIndexMap: Record<string, number> = {
    idle: 0,
    parse: 0,
    index: 1,
    done: 2,
    error: 2,
  };
  const stage = progress?.stage || 'idle';
  const stepCurrent = stageIndexMap[stage] ?? 0;
  const stepStatus =
    stage === 'error' ? 'error' : stage === 'done' ? 'finish' : progress?.running ? 'process' : 'wait';
  const percent =
    progress && progress.total > 0
      ? Math.min(Math.round((progress.parsed / progress.total) * 100), 100)
      : stage === 'done'
        ? 100
        : 0;

  const componentColumns: ColumnsType<ComponentItem> = [
    { title: '组件', dataIndex: 'name', width: 140 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => {
        const meta = STATUS_META[v] || { color: '#8c8c8c', label: v };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '延迟(ms)',
      dataIndex: 'latencyMs',
      width: 110,
      render: (v: number | null) => (v == null ? '-' : v),
    },
    { title: '详情', dataIndex: 'detail', ellipsis: true },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">运维监控</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            全链路健康检查与入库进度，每 3 秒自动刷新。
            {health?.checkedAt ? ` 最近检查：${health.checkedAt}` : ''}
          </Typography.Text>
          <div>
            <Tag color={overallMeta.color} style={{ fontSize: 14, padding: '4px 12px' }}>
              {overallMeta.label}
            </Tag>
          </div>
        </Space>
      </Card>

      {health?.alerts && health.alerts.length > 0 && (
        <Card title="告警" className="enterprise-card">
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            {health.alerts.map((a: string, i: number) => (
              <Alert key={i} type="error" showIcon message={a} />
            ))}
          </Space>
        </Card>
      )}

      <Card title="组件健康" className="enterprise-card">
        <Row gutter={[16, 16]}>
          {(health?.components || []).map((c: ComponentItem) => {
            const meta = STATUS_META[c.status] || { color: '#8c8c8c', label: c.status };
            return (
              <Col xs={24} sm={12} lg={8} key={c.name}>
                <Card
                  size="small"
                  style={{ borderTop: `3px solid ${meta.color}` }}
                >
                  <Space direction="vertical" size={4} style={{ width: '100%' }}>
                    <Space style={{ justifyContent: 'space-between', width: '100%' }}>
                      <Typography.Text strong>{c.name}</Typography.Text>
                      <Tag color={meta.color}>{meta.label}</Tag>
                    </Space>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      延迟：{c.latencyMs == null ? '-' : `${c.latencyMs} ms`}
                    </Typography.Text>
                    <Typography.Text
                      type="secondary"
                      style={{ fontSize: 12 }}
                      ellipsis={{ tooltip: c.detail }}
                    >
                      {c.detail}
                    </Typography.Text>
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>
        <Table
          rowKey="name"
          size="small"
          style={{ marginTop: 16 }}
          columns={componentColumns}
          dataSource={health?.components || []}
          pagination={false}
          locale={{ emptyText: '暂无健康数据' }}
        />
      </Card>

      <Card title="入库进度" className="enterprise-card">
        <Steps
          current={stepCurrent}
          status={stepStatus as any}
          items={[{ title: '解析文档' }, { title: '构建索引' }, { title: '完成' }]}
        />
        <div style={{ marginTop: 16 }}>
          <Space style={{ justifyContent: 'space-between', width: '100%' }}>
            <Typography.Text>
              {progress?.stageText || '空闲'}
              {progress?.running ? '（进行中）' : ''}
            </Typography.Text>
            <Typography.Text type="secondary">
              已解析 {progress?.parsed ?? 0} / {progress?.total ?? 0}
            </Typography.Text>
          </Space>
          <Progress
            percent={percent}
            status={stage === 'error' ? 'exception' : stage === 'done' ? 'success' : 'active'}
          />
          {progress?.message && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {progress.message}
            </Typography.Text>
          )}
          {progress?.files && progress.files.length > 0 && (
            <Space wrap style={{ marginTop: 12 }}>
              {progress.files.map((f: any, i: number) => (
                <Tag key={i} color="blue">
                  {typeof f === 'string' ? f : f.fileName || f.name || JSON.stringify(f)}
                </Tag>
              ))}
            </Space>
          )}
        </div>
      </Card>

      <Card title="平台总览" className="enterprise-card">
        <Row gutter={16}>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="文档文件数" value={overview?.documents?.files ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="向量块总数" value={overview?.documents?.chunks ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="今日 Token" value={overview?.tokens?.today ?? 0} />
            </Card>
          </Col>
          <Col xs={24} sm={12} lg={6}>
            <Card size="small">
              <Statistic title="评测批次" value={overview?.evalRuns ?? 0} />
            </Card>
          </Col>
        </Row>
      </Card>
    </Space>
  );
}
