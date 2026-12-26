import { useCallback, useState, type ReactNode } from 'react';
import {
  Alert,
  Button,
  Descriptions,
  Divider,
  Form,
  type FormInstance,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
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
} from '../../api/saas';
import {
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
  type StatusTone,
} from '../../components/ui';
import { formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import styles from './IntegrationsPage.module.css';

const { Text } = Typography;

/** 渠道图标：配色复用设计令牌（CSS 变量），禁止硬编码品牌色 */
export const PROVIDER_ICON: Record<string, ReactNode> = {
  FEISHU: <AliwangwangOutlined className={styles.providerFeishu} />,
  WECHAT_WORK: <WechatOutlined className={styles.providerWechat} />,
  DINGTALK: <DingdingOutlined className={styles.providerDingtalk} />,
  GENERIC: <CloudOutlined className={styles.providerGeneric} />,
};

/** 渠道状态语义 */
export const STATUS_META: Record<string, { text: string; tone: StatusTone }> = {
  ONLINE: { text: '在线', tone: 'success' },
  OFFLINE: { text: '离线', tone: 'error' },
  UNVERIFIED: { text: '未验证', tone: 'neutral' },
};

/** 推送场景语义 */
export const SCENE_META: Record<string, { text: string; tone: StatusTone }> = {
  DEVICE_ALARM: { text: '设备告警', tone: 'error' },
  DEVICE_REPORT: { text: '测试报告', tone: 'info' },
  ANALYSIS: { text: '报文分析', tone: 'warning' },
  MANUAL: { text: '手动推送', tone: 'neutral' },
};

/** 取渠道状态语义，未知值兜底为「未验证」 */
export function statusMeta(code?: string): { text: string; tone: StatusTone } {
  return STATUS_META[code || 'UNVERIFIED'] ?? STATUS_META.UNVERIFIED;
}

/** 取推送场景语义，未知值兜底为「手动推送」 */
export function sceneMeta(code?: string): { text: string; tone: StatusTone } {
  return SCENE_META[code || 'MANUAL'] ?? SCENE_META.MANUAL;
}

/** 场景化推送说明：让「接入 SaaS」从配置项变成可讲解的解决方案 */
export const SCENARIOS = [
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

/** 页面数据集合：渠道元数据 + 已接入列表 + 推送记录 + 总览指标 */
export interface IntegrationsBundle {
  providers: SaasProviderMeta[];
  items: SaasIntegration[];
  logs: SaasMessageLog[];
  overview: SaasOverview | null;
}

/** 拉取 SaaS 集成全部数据（移动页复用同一份逻辑） */
export async function loadIntegrations(): Promise<IntegrationsBundle> {
  const [providers, list, logs, overview] = await Promise.all([
    saasApi.providers(),
    saasApi.integrations(),
    saasApi.logs(undefined, 50),
    saasApi.overview(),
  ]);
  return { providers, items: list.items, logs, overview };
}

/** SaaS 集成中心（桌面）：统一接入飞书 / 企业微信 / 钉钉 / 通用 Webhook */
export default function IntegrationsPage() {
  const { data, loading, reload } = useAsync<IntegrationsBundle>(loadIntegrations);

  const providers = data?.providers ?? [];
  const items = data?.items ?? [];
  const logs = data?.logs ?? [];
  const overview = data?.overview ?? null;

  const [editOpen, setEditOpen] = useState(false);
  const [editing, setEditing] = useState<SaasIntegration | null>(null);
  const [form] = Form.useForm();
  const [pushForm] = Form.useForm();
  const [pushTarget, setPushTarget] = useState<SaasIntegration | null>(null);
  const [detail, setDetail] = useState<SaasIntegration | null>(null);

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
    const raw = await form.validateFields();
    const body: SaasIntegrationForm = {
      ...(raw as SaasIntegrationForm),
      enabled: Boolean(raw.enabled),
    };
    await saasApi.save(body, editing?.id);
    message.success(editing ? '渠道已更新' : '渠道已接入');
    setEditOpen(false);
    setEditing(null);
    reload();
  };

  const doTest = async (row: SaasIntegration) => {
    const saved = await saasApi.test(row.id);
    message.success(
      saved.status === 'ONLINE'
        ? `「${saved.name}」连通正常`
        : `「${saved.name}」连通失败，请检查配置`,
    );
    reload();
  };

  const doDelete = async (row: SaasIntegration) => {
    await saasApi.remove(row.id);
    message.success('已删除渠道');
    reload();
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
    reload();
  };

  /** 已接入渠道行的操作：测试 / 推送 / 编辑 / 详情 / 删除 */
  const renderRowActions = (row: SaasIntegration): ReactNode => (
    <Space wrap className={styles.rowActions}>
      <Button size="small" type="link" icon={<CheckCircleOutlined />} onClick={() => void doTest(row)}>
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
      <Popconfirm
        title="确认删除该渠道？"
        onConfirm={() => void doDelete(row)}
        okText="删除"
        cancelText="取消"
      >
        <Button size="small" type="link" danger icon={<DeleteOutlined />}>
          删除
        </Button>
      </Popconfirm>
    </Space>
  );

  /** 移动端卡片（窗口收窄到 <768px 时 DataTable 自动降级使用） */
  const renderIntegrationCard = (row: SaasIntegration): ReactNode => {
    const meta = statusMeta(row.status);
    return (
      <div className={styles.cardHead}>
        <div>
          <div className={styles.cardTitle}>
            {PROVIDER_ICON[row.provider]}
            <span>{row.name}</span>
          </div>
          <div className={styles.cardMeta}>
            {providerOf(row.provider)?.name || row.provider} · 最近验证 {row.lastVerifiedAt || '—'}
          </div>
        </div>
        <StatusTag tone={meta.tone}>{meta.text}</StatusTag>
      </div>
    );
  };

  const integrationColumns: ColumnsType<SaasIntegration> = [
    {
      title: '渠道',
      dataIndex: 'name',
      render: (name: string, row) => (
        <Space>
          {PROVIDER_ICON[row.provider]}
          <Text strong>{name}</Text>
        </Space>
      ),
    },
    {
      title: '类型',
      dataIndex: 'provider',
      render: (v: SaasProvider) => providerOf(v)?.name || v,
    },
    {
      title: '状态',
      dataIndex: 'status',
      render: (v?: string) => {
        const meta = statusMeta(v);
        return <StatusTag tone={meta.tone}>{meta.text}</StatusTag>;
      },
    },
    {
      title: '启用',
      dataIndex: 'enabled',
      render: (v: number) =>
        v === 1 ? (
          <StatusTag tone="success">已启用</StatusTag>
        ) : (
          <StatusTag tone="neutral">已停用</StatusTag>
        ),
    },
    {
      title: '最近验证',
      dataIndex: 'lastVerifiedAt',
      render: (v?: string) => v || '—',
    },
    { title: '操作', key: 'op', width: 320, render: (_, row) => renderRowActions(row) },
  ];

  const logColumns: ColumnsType<SaasMessageLog> = [
    {
      title: '场景',
      dataIndex: 'scene',
      render: (v?: string) => {
        const meta = sceneMeta(v);
        return <StatusTag tone={meta.tone}>{meta.text}</StatusTag>;
      },
    },
    { title: '标题', dataIndex: 'title', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      render: (v?: string) =>
        v === 'SUCCESS' ? (
          <StatusTag tone="success">成功</StatusTag>
        ) : (
          <StatusTag tone="error">失败</StatusTag>
        ),
    },
    { title: '耗时', dataIndex: 'costMs', render: (v?: number) => (v == null ? '—' : `${v}ms`) },
    { title: '时间', dataIndex: 'createTime', render: (v?: string) => v || '—' },
  ];

  const metrics: { label: string; value: number }[] = [
    { label: '已接入渠道', value: overview?.total ?? 0 },
    { label: '启用中', value: overview?.enabled ?? 0 },
    { label: '连通正常', value: overview?.online ?? 0 },
    { label: '今日推送', value: overview?.todayPush ?? 0 },
    { label: '今日成功', value: overview?.todaySuccess ?? 0 },
  ];

  return (
    <PageContainer
      title="SaaS 集成中心"
      description="统一接入飞书 / 企业微信 / 钉钉 / 通用 Webhook，把设备告警与测试报告自动投递到业务现场"
      extra={
        <Space wrap size={8}>
          <Button icon={<PlusOutlined />} type="primary" onClick={() => openCreate()}>
            接入新渠道
          </Button>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => reload()}>
            刷新
          </Button>
        </Space>
      }
    >
      <div className={styles.page}>
        <div className={styles.statGrid}>
          {metrics.map((m) => (
            <StatCard
              key={m.label}
              label={m.label}
              value={formatNumber(m.value)}
              loading={loading && !data}
            />
          ))}
          <StatCard
            label="推送成功率"
            value={overview?.successRate ?? '—'}
            unit={overview?.successRate != null ? '%' : undefined}
            loading={loading && !data}
          />
        </div>

        <SectionCard title="可选渠道" description="选择渠道类型后，按提示填写配置项即可完成接入">
          <div className={styles.providerGrid}>
            {providers.map((p) => {
              const count = items.filter((i) => i.provider === p.code).length;
              return (
                <div className={styles.providerCard} key={p.code}>
                  <div className={styles.providerHead}>
                    {PROVIDER_ICON[p.code]}
                    <span className={styles.providerName}>{p.name}</span>
                    <StatusTag tone="neutral" dot={false}>
                      {count} 个
                    </StatusTag>
                  </div>
                  <p className={styles.providerDesc}>{p.description}</p>
                  <Button block icon={<ApiOutlined />} onClick={() => openCreate(p.code)}>
                    配置{p.name}
                  </Button>
                </div>
              );
            })}
          </div>
        </SectionCard>

        <SectionCard title="已接入渠道" extra={<RocketOutlined />}>
          <DataTable<SaasIntegration>
            rowKey="id"
            size="middle"
            columns={integrationColumns}
            dataSource={items}
            loading={loading && !data}
            pagination={false}
            emptyText={
              <EmptyState title="尚未接入渠道" description="点击上方「接入新渠道」开始配置" />
            }
            mobileTitle={(r) => r.name}
            renderMobileCard={renderIntegrationCard}
            mobileActions={renderRowActions}
          />
        </SectionCard>

        <div className={styles.bottomGrid}>
          <SectionCard title="消息推送记录" extra={<SendOutlined />}>
            <DataTable<SaasMessageLog>
              rowKey="id"
              size="small"
              columns={logColumns}
              dataSource={logs}
              loading={loading && !data}
              pagination={{ pageSize: 8, hideOnSinglePage: true }}
              emptyText={<EmptyState title="暂无推送记录" description="推送后会在这里留痕" />}
            />
          </SectionCard>

          <SectionCard title="典型场景">
            <div className={styles.scenarioList}>
              {SCENARIOS.map((s) => {
                const meta = sceneMeta(s.key);
                return (
                  <div className={styles.scenarioItem} key={s.key}>
                    <Space>
                      <StatusTag tone={meta.tone}>{meta.text}</StatusTag>
                      <Text strong>{s.title}</Text>
                    </Space>
                    <div className={styles.scenarioDesc}>{s.desc}</div>
                  </div>
                );
              })}
            </div>
            <Divider />
            <Alert
              type="info"
              showIcon
              message="接入建议"
              description="飞书推荐使用「自定义机器人 Webhook」，无需审批即可在群内完成接入；如需按人定向推送，可改用自建应用机器人并开通 im:message 权限。"
            />
          </SectionCard>
        </div>
      </div>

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
        destroyOnHidden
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
        destroyOnHidden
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
            <Descriptions.Item label="状态">{statusMeta(detail.status).text}</Descriptions.Item>
            <Descriptions.Item label="Webhook">{detail.webhookUrl || '—'}</Descriptions.Item>
            <Descriptions.Item label="App ID">{detail.appId || '—'}</Descriptions.Item>
            <Descriptions.Item label="接收标识">{detail.receiveId || '—'}</Descriptions.Item>
            <Descriptions.Item label="最近验证">{detail.lastVerifiedAt || '—'}</Descriptions.Item>
            <Descriptions.Item label="备注">{detail.remark || '—'}</Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </PageContainer>
  );
}

/** 根据所选渠道动态渲染配置项，字段定义全部来自后端 /api/saas/providers */
export function DynamicFields({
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
        className={styles.formSection}
        message="选择渠道类型后，这里会展示该渠道需要填写的配置项与获取方式"
      />
    );
  }
  return (
    <div className={styles.formSection}>
      <div className={styles.formSectionTitle}>{meta.name} 配置</div>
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
