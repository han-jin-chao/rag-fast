import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  Alert,
  Badge,
  type BadgeProps,
  type FormInstance,
  Button,
  Card,
  Col,
  Descriptions,
  Divider,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  AliwangwangOutlined,
  ApiOutlined,
  CheckCircleOutlined,
  CloudOutlined,
  DeleteOutlined,
  DingdingOutlined,
  EditOutlined,
  PlusOutlined,
  ReloadOutlined,
  RocketOutlined,
  SendOutlined,
  WechatOutlined,
} from '@ant-design/icons';
import {
  saasApi,
  type SaasIntegration,
  type SaasIntegrationForm,
  type SaasMessageLog,
  type SaasOverview,
  type SaasProvider,
  type SaasProviderMeta,
} from '../api/saas';

const { Text, Paragraph, Title } = Typography;

const PROVIDER_ICON: Record<string, ReactNode> = {
  FEISHU: <AliwangwangOutlined style={{ color: '#3370ff' }} />,
  WECHAT_WORK: <WechatOutlined style={{ color: '#07c160' }} />,
  DINGTALK: <DingdingOutlined style={{ color: '#1677ff' }} />,
  GENERIC: <CloudOutlined style={{ color: '#722ed1' }} />,
};

const STATUS_META: Record<string, { text: string; color: string }> = {
  ONLINE: { text: '在线', color: 'success' },
  OFFLINE: { text: '离线', color: 'error' },
  UNVERIFIED: { text: '未验证', color: 'default' },
};

const SCENE_META: Record<string, { text: string; color: string }> = {
  DEVICE_ALARM: { text: '设备告警', color: 'red' },
  DEVICE_REPORT: { text: '测试报告', color: 'blue' },
  ANALYSIS: { text: '报文分析', color: 'geekblue' },
  MANUAL: { text: '手动推送', color: 'default' },
};

/** 场景化推送说明：让「接入 SaaS」从配置项变成可讲解的解决方案 */
const SCENARIOS = [
  {
    key: 'DEVICE_ALARM',
    title: '设备告警自动触达',
    desc: '测试批次出现失败或执行中断时，自动把告警推送到飞书群，运维无需守在平台前。',
  },
  {
    key: 'DEVICE_REPORT',
    title: '测试报告结构化投递',
    desc: '每次执行结束自动生成含通过率与失败步骤的报告卡片，同步给项目负责人与客户。',
  },
  {
    key: 'ANALYSIS',
    title: '报文分析结论共享',
    desc: 'AI 报文诊断结论可一键推送到技术群，便于多人协同定位协议问题。',
  },
  {
    key: 'MANUAL',
    title: '手动消息与连通性验证',
    desc: '支持在集成中心手动推送与连通性测试，接入后即可验证配置是否生效。',
  },
];

export default function IntegrationsPage() {
  const [providers, setProviders] = useState<SaasProviderMeta[]>([]);
  const [items, setItems] = useState<SaasIntegration[]>([]);
  const [logs, setLogs] = useState<SaasMessageLog[]>([]);
  const [overview, setOverview] = useState<SaasOverview | null>(null);
  const [loading, setLoading] = useState(false);

  const [editOpen, setEditOpen] = useState(false);
  const [editing, setEditing] = useState<SaasIntegration | null>(null);
  const [form] = Form.useForm();
  const [pushForm] = Form.useForm();
  const [pushTarget, setPushTarget] = useState<SaasIntegration | null>(null);
  const [detail, setDetail] = useState<SaasIntegration | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [meta, list, logList, ov] = await Promise.all([
        saasApi.providers(),
        saasApi.integrations(),
        saasApi.logs(undefined, 50),
        saasApi.overview(),
      ]);
      setProviders(meta);
      setItems(list.items);
      setLogs(logList);
      setOverview(ov);
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const providerOf = useCallback(
    (code?: string) => providers.find((p) => p.code === code),
    [providers],
  );

  /** 打开接入向导：按所选渠道动态生成配置项 */
  const openCreate = (providerCode?: SaasProvider) => {
    setEditing(null);
    const values: Record<string, unknown> = { enabled: true, provider: providerCode };
    const meta = providerOf(providerCode);
    if (meta?.code === 'FEISHU') {
      values.baseUrl = 'https://open.feishu.cn';
    }
    form.setFieldsValue(values);
    setEditOpen(true);
  };

  const openEdit = (row: SaasIntegration) => {
    setEditing(row);
    form.setFieldsValue({
      ...row,
      enabled: row.enabled === 1,
    });
    setEditOpen(true);
  };

  const submit = async () => {
    const values = await form.validateFields();
    const body: SaasIntegrationForm = {
      ...(values as SaasIntegrationForm),
      enabled: Boolean(values.enabled),
    };
    const saved = await saasApi.save(body, editing?.id);
    message.success(editing ? '渠道已更新' : '渠道已接入');
    setEditOpen(false);
    setEditing(null);
    await load();
    return saved;
  };

  const doTest = async (row: SaasIntegration) => {
    const saved = await saasApi.test(row.id);
    message.success(
      saved.status === 'ONLINE'
        ? `「${saved.name}」连通正常`
        : `「${saved.name}」连通失败，请检查配置`,
    );
    await load();
  };

  const doDelete = async (row: SaasIntegration) => {
    await saasApi.remove(row.id);
    message.success('已删除渠道');
    await load();
  };

  const doPush = async (body: { title: string; content: string }) => {
    if (!pushTarget) return;
    const result = await saasApi.push(pushTarget.id, {
      scene: 'MANUAL',
      title: body.title,
      content: body.content,
    });
    message.success(
      result.success ? `推送成功，耗时 ${result.costMs}ms` : `推送失败：${result.errorMsg || '未知原因'}`,
    );
    await load();
  };

  const columns = useMemo(
    () => [
      {
        title: '渠道',
        dataIndex: 'name',
        render: (name: string, row: SaasIntegration) => (
          <Space>
            {PROVIDER_ICON[row.provider]}
            <Text strong>{name}</Text>
          </Space>
        ),
      },
      {
        title: '类型',
        dataIndex: 'provider',
        render: (v: string) => providerOf(v)?.name || v,
      },
      {
        title: '状态',
        dataIndex: 'status',
        render: (v?: string) => {
          const meta = STATUS_META[v || 'UNVERIFIED'];
          return <Badge status={meta.color as BadgeProps['status']} text={meta.text} />;
        },
      },
      {
        title: '启用',
        dataIndex: 'enabled',
        render: (v: number) => (v === 1 ? <Tag color="success">已启用</Tag> : <Tag>已停用</Tag>),
      },
      {
        title: '最近验证',
        dataIndex: 'lastVerifiedAt',
        render: (v?: string) => v || '—',
      },
      {
        title: '操作',
        key: 'op',
        render: (_: unknown, row: SaasIntegration) => (
          <Space wrap>
            <Button size="small" type="link" icon={<CheckCircleOutlined />} onClick={() => doTest(row)}>
              测试
            </Button>
            <Button size="small" type="link" icon={<SendOutlined />} onClick={() => setPushTarget(row)}>
              推送
            </Button>
            <Button size="small" type="link" icon={<EditOutlined />} onClick={() => openEdit(row)}>
              编辑
            </Button>
            <Button size="small" type="link" onClick={() => setDetail(row)}>
              详情
            </Button>
            <Popconfirm title="确认删除该渠道？" onConfirm={() => doDelete(row)} okText="删除" cancelText="取消">
              <Button size="small" type="link" danger icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          </Space>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [providerOf, load],
  );

  return (
    <div>
      <Card style={{ marginBottom: 16, borderRadius: 8 }}>
        <Space style={{ width: '100%' }} align="center">
          <Space direction="vertical" size={4}>
            <Typography.Text strong style={{ fontSize: 20 }}>
              SaaS 集成中心
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
              统一接入飞书 / 企业微信 / 钉钉 / 通用 Webhook，把设备告警与测试报告自动投递到业务现场
            </Typography.Text>
          </Space>
          <div style={{ flex: 1 }} />
          <Button icon={<PlusOutlined />} type="primary" onClick={() => openCreate()}>
            接入新渠道
          </Button>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新
          </Button>
        </Space>
      </Card>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        {[
          { title: '已接入渠道', value: overview?.total ?? 0 },
          { title: '启用中', value: overview?.enabled ?? 0 },
          { title: '连通正常', value: overview?.online ?? 0 },
          { title: '今日推送', value: overview?.todayPush ?? 0 },
          { title: '今日成功', value: overview?.todaySuccess ?? 0 },
          {
            title: '推送成功率',
            value: overview?.successRate ?? '—',
            suffix: overview?.successRate != null ? '%' : '',
          },
        ].map((m) => (
          <Col xs={12} sm={8} md={4} key={m.title}>
            <Card size="small" style={{ borderRadius: 8 }}>
              <Statistic
                title={m.title}
                value={m.value}
                suffix={(m as { suffix?: string }).suffix}
                loading={loading}
              />
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        {providers.map((p) => {
          const count = items.filter((i) => i.provider === p.code).length;
          return (
            <Col xs={24} sm={12} lg={6} key={p.code}>
              <Card
                size="small"
                style={{ borderRadius: 8, height: '100%' }}
                title={
                  <Space>
                    {PROVIDER_ICON[p.code]}
                    <span>{p.name}</span>
                    <Tag>{count} 个</Tag>
                  </Space>
                }
                extra={
                  <Button type="link" size="small" icon={<PlusOutlined />} onClick={() => openCreate(p.code)}>
                    接入
                  </Button>
                }
              >
                <Paragraph type="secondary" style={{ minHeight: 44, fontSize: 13 }}>
                  {p.description}
                </Paragraph>
                <Button block icon={<ApiOutlined />} onClick={() => openCreate(p.code)}>
                  配置{p.name}
                </Button>
              </Card>
            </Col>
          );
        })}
      </Row>

      <Card
        title="已接入渠道"
        style={{ marginBottom: 16, borderRadius: 8 }}
        extra={<RocketOutlined />}
      >
        <Table
          rowKey="id"
          size="middle"
          loading={loading}
          dataSource={items}
          columns={columns}
          pagination={false}
          locale={{ emptyText: <Empty description="尚未接入渠道，点击上方「接入新渠道」开始" /> }}
        />
      </Card>

      <Row gutter={16}>
        <Col xs={24} lg={14}>
          <Card title="消息推送记录" style={{ borderRadius: 8 }} extra={<SendOutlined />}>
            <Table
              rowKey="id"
              size="small"
              loading={loading}
              dataSource={logs}
              pagination={{ pageSize: 8, hideOnSinglePage: true }}
              locale={{ emptyText: <Empty description="暂无推送记录" /> }}
              columns={[
                {
                  title: '场景',
                  dataIndex: 'scene',
                  render: (v?: string) => {
                    const meta = SCENE_META[v || 'MANUAL'];
                    return <Tag color={meta.color}>{meta.text}</Tag>;
                  },
                },
                { title: '标题', dataIndex: 'title', ellipsis: true },
                {
                  title: '状态',
                  dataIndex: 'status',
                  render: (v?: string) =>
                    v === 'SUCCESS' ? (
                      <Tag color="success">成功</Tag>
                    ) : (
                      <Tag color="error">失败</Tag>
                    ),
                },
                { title: '耗时', dataIndex: 'costMs', render: (v?: number) => (v == null ? '—' : `${v}ms`) },
                {
                  title: '时间',
                  dataIndex: 'createTime',
                  render: (v?: string) => v || '—',
                },
              ]}
            />
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="典型场景" style={{ borderRadius: 8 }}>
            <Space direction="vertical" size={14} style={{ width: '100%' }}>
              {SCENARIOS.map((s) => (
                <div key={s.key}>
                  <Space>
                    <Tag color={SCENE_META[s.key].color}>{SCENE_META[s.key].text}</Tag>
                    <Text strong>{s.title}</Text>
                  </Space>
                  <div style={{ color: '#8c8c8c', fontSize: 13, marginTop: 4 }}>{s.desc}</div>
                </div>
              ))}
            </Space>
            <Divider />
            <Alert
              type="info"
              showIcon
              message="接入建议"
              description="飞书推荐使用「自定义机器人 Webhook」，无需审批即可在群内完成接入；如需按人定向推送，可改用自建应用机器人并开通 im:message 权限。"
            />
          </Card>
        </Col>
      </Row>

      <Modal
        title={editing ? '编辑渠道' : '接入新渠道'}
        open={editOpen}
        onCancel={() => {
          setEditOpen(false);
          setEditing(null);
        }}
        onOk={submit}
        okText="保存"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Form.Item
            name="name"
            label="渠道名称"
            rules={[{ required: true, message: '请填写渠道名称' }]}
          >
            <Input placeholder="例如：飞书-设备告警群" />
          </Form.Item>
          <Form.Item
            name="provider"
            label="渠道类型"
            rules={[{ required: true, message: '请选择渠道类型' }]}
          >
            <Select
              placeholder="选择渠道类型"
              options={providers.map((p) => ({ value: p.code, label: p.name }))}
              onChange={(v: SaasProvider) => {
                if (v === 'FEISHU' && !form.getFieldValue('baseUrl')) {
                  form.setFieldValue('baseUrl', 'https://open.feishu.cn');
                }
              }}
            />
          </Form.Item>
          <DynamicFields form={form} providers={providers} />
          <Form.Item name="enabled" label="启用该渠道" valuePropName="checked">
            <Switch checkedChildren="启用" unCheckedChildren="停用" />
          </Form.Item>
          <Form.Item name="remark" label="备注">
            <Input.TextArea rows={2} placeholder="负责人、用途、生效范围等" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`推送消息 · ${pushTarget?.name ?? ''}`}
        open={!!pushTarget}
        onCancel={() => setPushTarget(null)}
        onOk={async () => {
          const values = await pushForm.validateFields();
          await doPush(values);
          setPushTarget(null);
        }}
        okText="发送"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={pushForm} layout="vertical" preserve={false}>
          <Form.Item name="title" label="消息标题" rules={[{ required: true, message: '请填写标题' }]}>
            <Input placeholder="设备通讯 · 手动推送" />
          </Form.Item>
          <Form.Item name="content" label="消息内容" rules={[{ required: true, message: '请填写内容' }]}>
            <Input.TextArea rows={5} placeholder="支持飞书 lark_md 语法的 markdown 内容" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="渠道详情"
        open={!!detail}
        onCancel={() => setDetail(null)}
        footer={<Button onClick={() => setDetail(null)}>关闭</Button>}
      >
        {detail && (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="名称">{detail.name}</Descriptions.Item>
            <Descriptions.Item label="类型">{providerOf(detail.provider)?.name}</Descriptions.Item>
            <Descriptions.Item label="状态">
              {STATUS_META[detail.status || 'UNVERIFIED']?.text}
            </Descriptions.Item>
            <Descriptions.Item label="Webhook">{detail.webhookUrl || '—'}</Descriptions.Item>
            <Descriptions.Item label="App ID">{detail.appId || '—'}</Descriptions.Item>
            <Descriptions.Item label="接收标识">{detail.receiveId || '—'}</Descriptions.Item>
            <Descriptions.Item label="最近验证">{detail.lastVerifiedAt || '—'}</Descriptions.Item>
            <Descriptions.Item label="备注">{detail.remark || '—'}</Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}

/** 根据所选渠道动态渲染配置项，字段定义全部来自后端 /api/saas/providers */
function DynamicFields({
  form,
  providers,
}: {
  form: FormInstance;
  providers: SaasProviderMeta[];
}) {
  const provider = Form.useWatch('provider', form);
  const meta = providers.find((p) => p.code === provider);
  if (!meta) {
    return (
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="选择渠道类型后，这里会展示该渠道需要填写的配置项与获取方式"
      />
    );
  }
  return (
    <div style={{ marginBottom: 16 }}>
      <Title level={5} style={{ marginBottom: 8 }}>
        {meta.name} 配置
      </Title>
      {meta.fields.map((f) => (
        <Form.Item
          key={f.name}
          name={f.name}
          label={f.label}
          rules={[{ required: f.required, message: `请填写${f.label}` }]}
          extra={f.tips}
        >
          {f.type === 'password' ? (
            <Input.Password placeholder={f.placeholder} />
          ) : (
            <Input placeholder={f.placeholder} />
          )}
        </Form.Item>
      ))}
    </div>
  );
}
