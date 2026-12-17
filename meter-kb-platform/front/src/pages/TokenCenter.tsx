import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
  InputNumber,
  Modal,
  Progress,
  Row,
  Select,
  Space,
  Table,
  Tag,
  message,
} from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { tokenApi, userApi } from '../api';
import type {
  MyQuota,
  TokenOverview,
  TokenQuota,
  TokenStatus,
  TokenUsageRecord,
  UserItem,
} from '../api/types';

/** 数字千分位 */
const fmt = (n: number) => (n ?? 0).toLocaleString('zh-CN');

/** Token 计量与配额中台：全员看自己的用量与配额，管理员额外看全局看板并分配配额 */
export default function TokenCenterPage() {
  const [status, setStatus] = useState<TokenStatus | null>(null);
  const [overview, setOverview] = useState<TokenOverview | null>(null);
  const [myQuota, setMyQuota] = useState<MyQuota | null>(null);
  const [records, setRecords] = useState<TokenUsageRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [assignTarget, setAssignTarget] = useState<UserItem | null>(null);
  const [userOptions, setUserOptions] = useState<UserItem[]>([]);
  const [assignForm] = Form.useForm<{
    quota: number;
    period: string;
    status: number;
  }>();

  const isAdmin = status?.role === 'ADMIN';

  // 管理员：加载在册用户，供「按用户分配」下拉选择
  useEffect(() => {
    if (!isAdmin) return;
    userApi
      .list({ page: 1, size: 100 })
      .then((p) => setUserOptions(p.records))
      .catch(() => setUserOptions([]));
  }, [isAdmin]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [st, q] = await Promise.all([tokenApi.status(), tokenApi.myQuota()]);
      setStatus(st);
      setMyQuota(q);
      if (st.role === 'ADMIN') {
        setOverview(await tokenApi.overview(30));
      }
      setRecords((await tokenApi.records({ limit: 100 })).records);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openAssign = (user: UserItem) => {
    const current = overview?.quotas.find((x) => x.user_id === String(user.id));
    setAssignTarget(user);
    assignForm.setFieldsValue({
      quota: current?.quota ?? status?.quotaDefault ?? 2000000,
      period: current?.period ?? status?.quotaPeriod ?? 'month',
      status: current?.status ?? 1,
    });
  };

  const saveAssign = async () => {
    if (!assignTarget) return;
    const values = await assignForm.validateFields();
    await tokenApi.assignQuota({
      userId: String(assignTarget.id),
      quota: values.quota,
      username: assignTarget.username,
      period: values.period,
      status: values.status,
    });
    message.success(`已更新「${assignTarget.username}」的 Token 配额`);
    setAssignTarget(null);
    load();
  };

  const resetUsed = async (q: TokenQuota) => {
    await tokenApi.resetQuota(q.user_id);
    message.success(`已清零「${q.username || q.user_id}」本周期用量`);
    load();
  };

  const summary = overview?.summary;
  const hitRate =
    summary && summary.calls > 0 ? Math.round((summary.cacheHits / summary.calls) * 100) : 0;

  const quotaColumns: ColumnsType<TokenQuota> = [
    { title: '用户ID', dataIndex: 'user_id', width: 90 },
    { title: '用户名', dataIndex: 'username', width: 130 },
    {
      title: '配额上限',
      dataIndex: 'quota',
      width: 130,
      render: (v: number) => (v === 0 ? <Tag>不限</Tag> : fmt(v)),
    },
    {
      title: '已用 / 剩余',
      key: 'used',
      width: 200,
      render: (_, r) => (
        <Space size={6}>
          <span>{fmt(r.effectiveUsed)}</span>
          <Progress
            percent={r.quota ? Math.min(Math.round((r.effectiveUsed / r.quota) * 100), 100) : 0}
            size="small"
            style={{ width: 90 }}
            status={r.quota && r.effectiveUsed >= r.quota ? 'exception' : 'normal'}
          />
        </Space>
      ),
    },
    { title: '周期', dataIndex: 'period', width: 90 },
    { title: '周期键', dataIndex: 'period_key', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (s: number) => (s === 1 ? <Tag color="green">限制中</Tag> : <Tag>已停用</Tag>),
    },
    {
      title: '操作',
      width: 150,
      render: (_, r) => (
        <Space>
          <Button
            type="link"
            size="small"
            onClick={async () => {
              const list = await userApi.list({ page: 1, size: 100, keyword: r.username || undefined });
              const hit = list.records.find((u) => String(u.id) === r.user_id);
              if (hit) openAssign(hit);
              else message.warning('该用户不在用户列表中，无法调整（仅支持在册用户）');
            }}
          >
            调整
          </Button>
          <Button type="link" size="small" danger onClick={() => resetUsed(r)}>
            清零用量
          </Button>
        </Space>
      ),
    },
  ];

  const recordColumns: ColumnsType<TokenUsageRecord> = [
    {
      title: '时间',
      dataIndex: 'ts',
      width: 160,
      render: (v: number) => new Date(v * 1000).toLocaleString('zh-CN'),
    },
    { title: '用户', dataIndex: 'username', width: 100, render: (v: string, r) => v || r.user_id },
    { title: '场景', dataIndex: 'scene', width: 90 },
    { title: '模式', dataIndex: 'mode', width: 80 },
    { title: '模型', dataIndex: 'model', width: 130 },
    {
      title: '缓存',
      dataIndex: 'cache_hit',
      width: 80,
      render: (v: number) => (v === 1 ? <Tag color="cyan">命中</Tag> : <Tag>未命中</Tag>),
    },
    { title: '输入', dataIndex: 'prompt_tokens', width: 100, render: fmt },
    { title: '输出', dataIndex: 'completion_tokens', width: 100, render: fmt },
    { title: '合计', dataIndex: 'total_tokens', width: 100, render: fmt },
    { title: '耗时(ms)', dataIndex: 'latency_ms', width: 100, render: fmt },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        title="Token 计量与配额中台"
        extra={
          <Space>
            <Tag color={status?.enabled ? 'green' : 'default'}>
              计量{status?.enabled ? '已开启' : '已关闭'}
            </Tag>
            <Tag color={status?.quotaEnabled ? 'gold' : 'default'}>
              配额拦截{status?.quotaEnabled ? '已开启' : '未开启'}
            </Tag>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
          </Space>
        }
      >
        {!status?.enabled && <Alert type="warning" message="Token 计量未启用，当前不采集用量" />}
        <Row gutter={16}>
          <Col span={6}>
            <Card size="small">
              <div className="stat-label">累计调用</div>
              <div className="stat-value">{fmt(summary?.calls ?? 0)}</div>
              <div className="stat-sub">近 30 天 · 缓存命中 {fmt(summary?.cacheHits ?? 0)} 次（{hitRate}%）</div>
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small">
              <div className="stat-label">累计 Token</div>
              <div className="stat-value">{fmt(summary?.totalTokens ?? 0)}</div>
              <div className="stat-sub">
                输入 {fmt(summary?.promptTokens ?? 0)} / 输出 {fmt(summary?.completionTokens ?? 0)}
              </div>
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small">
              <div className="stat-label">我的配额</div>
              <div className="stat-value">
                {fmt(myQuota?.used ?? 0)}
                <span className="stat-sub"> / {myQuota?.quota === 0 ? '不限' : fmt(myQuota?.quota ?? 0)}</span>
              </div>
              <Progress
                percent={
                  myQuota?.quota
                    ? Math.min(Math.round((myQuota.used / myQuota.quota) * 100), 100)
                    : 0
                }
                status={myQuota?.allowed === false ? 'exception' : 'normal'}
              />
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small">
              <div className="stat-label">降本策略</div>
              <div className="stat-sub" style={{ marginTop: 6 }}>
                上下文裁剪 {status?.trimContext ? '开' : '关'}（预算 {fmt(status?.contextTokenBudget ?? 0)}）
                <br />
                语义缓存 {status?.cacheEnabled ? '开' : '关'}（相似度 {status?.cacheSimilarity ?? 0}）
              </div>
            </Card>
          </Col>
        </Row>
      </Card>

      {isAdmin && summary && (
        <Card title="全局用量（近 30 天）">
          <Row gutter={16}>
            <Col span={12}>
              <Descriptions title="按场景" size="small" column={1} bordered>
                {summary.byScene.map((s) => (
                  <Descriptions.Item key={s.scene} label={s.scene || '未标注'}>
                    {fmt(s.tokens)} token / {fmt(s.calls)} 次
                  </Descriptions.Item>
                ))}
                {summary.byScene.length === 0 && <Descriptions.Item label="-">暂无数据</Descriptions.Item>}
              </Descriptions>
            </Col>
            <Col span={12}>
              <Descriptions title="按用户 Top" size="small" column={1} bordered>
                {summary.byUser.slice(0, 8).map((u) => (
                  <Descriptions.Item key={u.user_id} label={u.username || u.user_id}>
                    {fmt(u.tokens)} token / {fmt(u.calls)} 次
                  </Descriptions.Item>
                ))}
                {summary.byUser.length === 0 && <Descriptions.Item label="-">暂无数据</Descriptions.Item>}
              </Descriptions>
            </Col>
          </Row>
        </Card>
      )}

      {isAdmin && (
        <Card
          title="配额分配"
          extra={
            <Space>
              <Select
                size="small"
                showSearch
                style={{ width: 220 }}
                placeholder="选择用户"
                optionFilterProp="label"
                onChange={(v) => {
                  const hit = userOptions.find((u) => u.id === v);
                  if (hit) openAssign(hit);
                }}
                options={userOptions.map((u) => ({
                  value: u.id,
                  label: `${u.username}（#${u.id}）`,
                }))}
              />
              <Button
                type="primary"
                onClick={async () => {
                  const list = await userApi.list({ page: 1, size: 100 });
                  if (list.records.length === 0) {
                    message.warning('用户列表为空');
                    return;
                  }
                  openAssign(list.records[0]);
                }}
              >
                按用户分配
              </Button>
            </Space>
          }
        >
          <Table
            rowKey="user_id"
            size="small"
            loading={loading}
            columns={quotaColumns}
            dataSource={overview?.quotas ?? []}
            pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 个用户` }}
            locale={{ emptyText: <Empty description="暂无配额记录（用户首次提问后自动生成）" /> }}
          />
        </Card>
      )}

      <Card title="调用流水（最近 100 条）">
        <Table
          rowKey="id"
          size="small"
          loading={loading}
          columns={recordColumns}
          dataSource={records}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
          locale={{ emptyText: <Empty description="暂无调用记录" /> }}
        />
      </Card>

      <Modal
        title={`分配 Token 配额：${assignTarget?.username ?? ''}`}
        open={!!assignTarget}
        onOk={saveAssign}
        onCancel={() => setAssignTarget(null)}
        okText="保存"
        destroyOnClose
      >
        <Form form={assignForm} layout="vertical" preserve={false}>
          <Form.Item name="quota" label="周期配额上限（0 表示不限）" rules={[{ required: true }]}>
            <InputNumber min={0} step={100000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="period" label="配额周期" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'day', label: '按天' },
                { value: 'month', label: '按月' },
                { value: 'total', label: '累计不清零' },
              ]}
            />
          </Form.Item>
          <Form.Item name="status" label="是否启用配额限制">
            <Select
              options={[
                { value: 1, label: '启用（超额拒绝）' },
                { value: 0, label: '停用（仅计量不拦截）' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
