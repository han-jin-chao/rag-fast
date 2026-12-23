import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Tabs,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { csApi } from '../api';
import type { CsHandoff, CsQcRecord, CsQcRule, CsSatisfaction, CsTag } from '../api/types';

interface HandoffForm {
  conversationId: number;
  reason?: string;
}

interface SatisfactionForm {
  conversationId: number;
  score: number;
  tag?: string;
  comment?: string;
}

interface TagForm {
  conversationId: number;
  tagName: string;
}

type QcRuleForm = {
  name: string;
  ruleType?: string;
  keywords?: string;
  score?: number;
  enabled?: number;
};

interface ScanForm {
  conversationId: number;
  messageId?: number;
  content: string;
}

const SCORE_OPTIONS = [
  { label: '1 分', value: 1 },
  { label: '2 分', value: 2 },
  { label: '3 分', value: 3 },
  { label: '4 分', value: 4 },
  { label: '5 分', value: 5 },
];

const STATUS_COLOR: Record<string, string> = {
  PENDING: 'orange',
  ACCEPTED: 'blue',
  FINISHED: 'green',
  ABANDONED: 'default',
};

const QC_STATUS_COLOR: Record<string, string> = {
  PENDING: 'orange',
  CONFIRMED: 'red',
  IGNORED: 'default',
};

/** AI 客服：人工接管 / 满意度 / 会话标签 / 质检 */
export default function CustomerService() {
  // ---------- 人工接管 ----------
  const [queue, setQueue] = useState<CsHandoff[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);
  const [handoffForm] = Form.useForm<HandoffForm>();

  const loadQueue = async () => {
    setQueueLoading(true);
    try {
      setQueue(await csApi.handoffQueue());
    } catch {
      // 拦截器已提示
    } finally {
      setQueueLoading(false);
    }
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const submitHandoff = async () => {
    const values = await handoffForm.validateFields();
    try {
      await csApi.requestHandoff({ conversationId: values.conversationId, reason: values.reason });
      message.success('已发起转人工');
      handoffForm.resetFields();
      loadQueue();
    } catch {
      // 拦截器已提示
    }
  };

  const acceptHandoff = async (id: number) => {
    try {
      await csApi.acceptHandoff(id);
      message.success('已接入');
      loadQueue();
    } catch {
      // 拦截器已提示
    }
  };

  const finishHandoff = async (id: number) => {
    try {
      await csApi.finishHandoff(id);
      message.success('已完成');
      loadQueue();
    } catch {
      // 拦截器已提示
    }
  };

  const abandonHandoff = async (id: number) => {
    try {
      await csApi.abandonHandoff(id);
      message.success('已放弃');
      loadQueue();
    } catch {
      // 拦截器已提示
    }
  };

  const queueColumns: ColumnsType<CsHandoff> = [
    { title: '会话ID', dataIndex: 'conversationId', key: 'conversationId', width: 110 },
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '原因', dataIndex: 'reason', key: 'reason', ellipsis: true },
    { title: '排队等级', dataIndex: 'queueLevel', key: 'queueLevel', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (s?: string) => <Tag color={STATUS_COLOR[s ?? ''] ?? 'default'}>{s ?? '-'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 200,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => acceptHandoff(r.id)}>
            接入
          </Button>
          <Button type="link" size="small" onClick={() => finishHandoff(r.id)}>
            完成
          </Button>
          <Popconfirm title="确认放弃该接管请求？" onConfirm={() => abandonHandoff(r.id)}>
            <Button type="link" size="small" danger>
              放弃
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // ---------- 满意度 ----------
  const [satisfactionForm] = Form.useForm<SatisfactionForm>();
  const [satisfactionResult, setSatisfactionResult] = useState<CsSatisfaction | null>(null);
  const [queryConvId, setQueryConvId] = useState<number | undefined>(undefined);

  const submitSatisfaction = async () => {
    const values = await satisfactionForm.validateFields();
    try {
      const res = await csApi.submitSatisfaction({
        conversationId: values.conversationId,
        score: values.score,
        tag: values.tag,
        comment: values.comment,
      });
      message.success('满意度已提交');
      setSatisfactionResult(res);
      setQueryConvId(values.conversationId);
    } catch {
      // 拦截器已提示
    }
  };

  const querySatisfaction = async () => {
    if (queryConvId === undefined) {
      message.warning('请输入会话ID');
      return;
    }
    try {
      const res = await csApi.satisfaction(queryConvId);
      setSatisfactionResult(res);
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- 会话标签 ----------
  const [tagForm] = Form.useForm<TagForm>();
  const [tags, setTags] = useState<CsTag[]>([]);
  const [tagConvId, setTagConvId] = useState<number | undefined>(undefined);

  const loadTags = async () => {
    if (tagConvId === undefined) {
      message.warning('请输入会话ID');
      return;
    }
    try {
      setTags(await csApi.tags(tagConvId));
    } catch {
      // 拦截器已提示
    }
  };

  const addTag = async () => {
    const values = await tagForm.validateFields();
    try {
      await csApi.addTag({ conversationId: values.conversationId, tagName: values.tagName });
      message.success('已添加标签');
      setTagConvId(values.conversationId);
      tagForm.resetFields();
      loadTagsByConv(values.conversationId);
    } catch {
      // 拦截器已提示
    }
  };

  const loadTagsByConv = async (conversationId: number) => {
    try {
      setTags(await csApi.tags(conversationId));
    } catch {
      // 拦截器已提示
    }
  };

  const removeTag = async (id: number) => {
    try {
      await csApi.removeTag(id);
      message.success('已删除标签');
      if (tagConvId !== undefined) loadTagsByConv(tagConvId);
    } catch {
      // 拦截器已提示
    }
  };

  const tagColumns: ColumnsType<CsTag> = [
    { title: '标签', dataIndex: 'tagName', key: 'tagName' },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_, r) => (
        <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(r.id)}>
          <Button type="link" size="small" danger>
            删除
          </Button>
        </Popconfirm>
      ),
    },
  ];

  // ---------- 质检 ----------
  const [rules, setRules] = useState<CsQcRule[]>([]);
  const [rulesTotal, setRulesTotal] = useState(0);
  const [rulesPage, setRulesPage] = useState(1);
  const [rulesLoading, setRulesLoading] = useState(false);
  const [ruleModal, setRuleModal] = useState(false);
  const [ruleSubmitting, setRuleSubmitting] = useState(false);
  const [editingRule, setEditingRule] = useState<CsQcRule | null>(null);
  const [ruleForm] = Form.useForm<QcRuleForm>();

  const loadRules = async (p = 1) => {
    setRulesLoading(true);
    try {
      const data = await csApi.qcRules({ page: p, size: 10 });
      setRules(data.records);
      setRulesTotal(data.total);
      setRulesPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRulesLoading(false);
    }
  };

  useEffect(() => {
    loadRules(1);
  }, []);

  const openCreateRule = () => {
    setEditingRule(null);
    ruleForm.resetFields();
    ruleForm.setFieldsValue({ enabled: 1 });
    setRuleModal(true);
  };

  const openEditRule = (r: CsQcRule) => {
    setEditingRule(r);
    ruleForm.setFieldsValue({
      name: r.name,
      ruleType: r.ruleType,
      keywords: r.keywords,
      score: r.score,
      enabled: r.enabled,
    });
    setRuleModal(true);
  };

  const submitRule = async () => {
    const values = await ruleForm.validateFields();
    setRuleSubmitting(true);
    try {
      if (editingRule) {
        await csApi.updateQcRule(editingRule.id, values);
        message.success('已更新规则');
      } else {
        await csApi.createQcRule(values);
        message.success('已创建规则');
      }
      setRuleModal(false);
      loadRules(rulesPage);
    } catch {
      // 校验或请求失败
    } finally {
      setRuleSubmitting(false);
    }
  };

  const removeRule = async (id: number) => {
    try {
      await csApi.removeQcRule(id);
      message.success('已删除规则');
      loadRules(rulesPage);
    } catch {
      // 拦截器已提示
    }
  };

  const ruleColumns: ColumnsType<CsQcRule> = [
    { title: '名称', dataIndex: 'name', key: 'name' },
    { title: '类型', dataIndex: 'ruleType', key: 'ruleType', width: 110 },
    { title: '关键词', dataIndex: 'keywords', key: 'keywords', ellipsis: true },
    { title: '扣分', dataIndex: 'score', key: 'score', width: 80 },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 80,
      render: (e?: number) => <Tag color={e ? 'green' : 'default'}>{e ? '启用' : '停用'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEditRule(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该规则？" onConfirm={() => removeRule(r.id)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // 消息扫描
  const [scanForm] = Form.useForm<ScanForm>();
  const [records, setRecords] = useState<CsQcRecord[]>([]);
  const [recordsTotal, setRecordsTotal] = useState(0);
  const [recordsPage, setRecordsPage] = useState(1);
  const [recordsLoading, setRecordsLoading] = useState(false);

  const loadRecords = async (p = 1, convId?: number) => {
    setRecordsLoading(true);
    try {
      const data = await csApi.qcRecords({
        page: p,
        size: 10,
        conversationId: convId,
      });
      setRecords(data.records);
      setRecordsTotal(data.total);
      setRecordsPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRecordsLoading(false);
    }
  };

  useEffect(() => {
    loadRecords(1);
  }, []);

  const submitScan = async () => {
    const values = await scanForm.validateFields();
    try {
      await csApi.scanMessage({
        conversationId: values.conversationId,
        messageId: values.messageId,
        content: values.content,
      });
      message.success('扫描完成');
      loadRecords(1, values.conversationId);
    } catch {
      // 拦截器已提示
    }
  };

  const reviewRecord = async (id: number, status: 'CONFIRMED' | 'IGNORED') => {
    try {
      await csApi.reviewQcRecord(id, status);
      message.success(status === 'CONFIRMED' ? '已确认' : '已忽略');
      loadRecords(recordsPage);
    } catch {
      // 拦截器已提示
    }
  };

  const recordColumns: ColumnsType<CsQcRecord> = [
    { title: '会话ID', dataIndex: 'conversationId', key: 'conversationId', width: 100 },
    { title: '消息ID', dataIndex: 'messageId', key: 'messageId', width: 90 },
    { title: '命中规则', dataIndex: 'ruleName', key: 'ruleName', ellipsis: true },
    { title: '命中内容', dataIndex: 'hitContent', key: 'hitContent', ellipsis: true },
    { title: '扣分', dataIndex: 'deductScore', key: 'deductScore', width: 80 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s?: string) => <Tag color={QC_STATUS_COLOR[s ?? ''] ?? 'default'}>{s ?? '-'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => reviewRecord(r.id, 'CONFIRMED')}>
            确认
          </Button>
          <Button type="link" size="small" onClick={() => reviewRecord(r.id, 'IGNORED')}>
            忽略
          </Button>
        </Space>
      ),
    },
  ];

  const tabItems = [
    {
      key: 'handoff',
      label: '人工接管',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card size="small" title="发起转人工">
            <Form form={handoffForm} layout="inline">
              <Form.Item name="conversationId" label="会话ID" rules={[{ required: true, message: '请输入会话ID' }]}>
                <InputNumber placeholder="会话ID" style={{ width: 180 }} />
              </Form.Item>
              <Form.Item name="reason" label="原因">
                <Input placeholder="转人工原因" style={{ width: 260 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={submitHandoff}>
                  提交
                </Button>
              </Form.Item>
            </Form>
          </Card>
          <Card size="small" title="待接入队列">
            <Table<CsHandoff>
              rowKey="id"
              loading={queueLoading}
              dataSource={queue}
              columns={queueColumns}
              pagination={false}
              locale={{ emptyText: <Empty description="暂无待接入会话" /> }}
            />
          </Card>
        </Space>
      ),
    },
    {
      key: 'satisfaction',
      label: '满意度',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card size="small" title="提交满意度">
            <Form form={satisfactionForm} layout="inline">
              <Form.Item name="conversationId" label="会话ID" rules={[{ required: true, message: '请输入会话ID' }]}>
                <InputNumber placeholder="会话ID" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item name="score" label="评分" rules={[{ required: true, message: '请选择评分' }]}>
                <Select options={SCORE_OPTIONS} style={{ width: 120 }} placeholder="1-5 分" />
              </Form.Item>
              <Form.Item name="tag" label="标签">
                <Input placeholder="满意度标签" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item name="comment" label="评论">
                <Input placeholder="评论内容" style={{ width: 200 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={submitSatisfaction}>
                  提交
                </Button>
              </Form.Item>
            </Form>
          </Card>
          <Card size="small" title="按会话查询满意度">
            <Space style={{ marginBottom: 12 }} wrap>
              <Input
                placeholder="会话ID"
                value={queryConvId ?? ''}
                onChange={(e) => {
                  const v = e.target.value.trim();
                  setQueryConvId(v ? Number(v) : undefined);
                }}
                style={{ width: 200 }}
              />
              <Button type="primary" onClick={querySatisfaction}>
                查询
              </Button>
            </Space>
            {satisfactionResult ? (
              <Space direction="vertical">
                <div>
                  会话ID：{satisfactionResult.conversationId}　评分：
                  <Tag color="gold">{satisfactionResult.score}</Tag>
                </div>
                <div>标签：{satisfactionResult.tag ?? '-'}</div>
                <div>评论：{satisfactionResult.comment ?? '-'}</div>
              </Space>
            ) : (
              <Empty description="暂无满意度数据" />
            )}
          </Card>
        </Space>
      ),
    },
    {
      key: 'tags',
      label: '会话标签',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card size="small" title="添加标签">
            <Form form={tagForm} layout="inline">
              <Form.Item name="conversationId" label="会话ID" rules={[{ required: true, message: '请输入会话ID' }]}>
                <InputNumber placeholder="会话ID" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item name="tagName" label="标签名" rules={[{ required: true, message: '请输入标签名' }]}>
                <Input placeholder="标签名" style={{ width: 180 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={addTag}>
                  添加
                </Button>
              </Form.Item>
            </Form>
          </Card>
          <Card size="small" title="会话标签列表">
            <Space style={{ marginBottom: 12 }} wrap>
              <Input
                placeholder="会话ID"
                value={tagConvId ?? ''}
                onChange={(e) => {
                  const v = e.target.value.trim();
                  setTagConvId(v ? Number(v) : undefined);
                }}
                style={{ width: 200 }}
              />
              <Button type="primary" onClick={loadTags}>
                加载
              </Button>
            </Space>
            <Table<CsTag>
              rowKey="id"
              dataSource={tags}
              columns={tagColumns}
              pagination={false}
              locale={{ emptyText: <Empty description="暂无标签" /> }}
            />
          </Card>
        </Space>
      ),
    },
    {
      key: 'qc',
      label: '质检',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card
            size="small"
            title="质检规则"
            extra={
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreateRule}>
                新建规则
              </Button>
            }
          >
            <Table<CsQcRule>
              rowKey="id"
              loading={rulesLoading}
              dataSource={rules}
              columns={ruleColumns}
              pagination={{
                current: rulesPage,
                pageSize: 10,
                total: rulesTotal,
                showTotal: (t) => `共 ${t} 条`,
                onChange: (p) => loadRules(p),
              }}
              locale={{ emptyText: <Empty description="暂无规则" /> }}
            />
          </Card>
          <Card size="small" title="消息扫描">
            <Form form={scanForm} layout="inline">
              <Form.Item name="conversationId" label="会话ID" rules={[{ required: true, message: '请输入会话ID' }]}>
                <InputNumber placeholder="会话ID" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item name="messageId" label="消息ID">
                <InputNumber placeholder="消息ID" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item name="content" label="内容" rules={[{ required: true, message: '请输入内容' }]}>
                <Input placeholder="待扫描消息内容" style={{ width: 260 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={submitScan}>
                  扫描
                </Button>
              </Form.Item>
            </Form>
          </Card>
          <Card size="small" title="质检记录">
            <Table<CsQcRecord>
              rowKey="id"
              loading={recordsLoading}
              dataSource={records}
              columns={recordColumns}
              pagination={{
                current: recordsPage,
                pageSize: 10,
                total: recordsTotal,
                showTotal: (t) => `共 ${t} 条`,
                onChange: (p) => loadRecords(p),
              }}
              locale={{ emptyText: <Empty description="暂无质检记录" /> }}
            />
          </Card>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">AI 客服</span>
      </div>
      <Tabs items={tabItems} />

      <Modal
        title={editingRule ? '编辑质检规则' : '新建质检规则'}
        open={ruleModal}
        onCancel={() => setRuleModal(false)}
        onOk={submitRule}
        confirmLoading={ruleSubmitting}
        destroyOnClose
      >
        <Form form={ruleForm} layout="vertical">
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入规则名称' }]}>
            <Input placeholder="规则名称" />
          </Form.Item>
          <Form.Item name="ruleType" label="类型">
            <Input placeholder="规则类型" />
          </Form.Item>
          <Form.Item name="keywords" label="关键词">
            <Input placeholder="多个关键词用逗号分隔" />
          </Form.Item>
          <Form.Item name="score" label="扣分">
            <InputNumber placeholder="命中扣分" style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="enabled" label="启用">
            <Select
              options={[
                { label: '启用', value: 1 },
                { label: '停用', value: 0 },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}