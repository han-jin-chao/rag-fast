import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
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
  Tooltip,
  Typography,
  message,
} from 'antd';
import { PlusOutlined, UploadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../api';
import type { EvalCase, EvalCaseStats, EvalGroupPreset } from '../api/types';
import CaseImportModal from '../components/eval/CaseImportModal';
import CaseDetailDrawer from '../components/eval/CaseDetailDrawer';

interface CaseForm {
  groupName: string;
  caseCode?: string;
  category?: string;
  priority?: 'P0' | 'P1' | 'P2';
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: boolean;
}

const CATEGORY_OPTIONS = ['功能', '性能', '安全', '边界', '回归', '合规'].map((c) => ({
  label: c,
  value: c,
}));

const PRIORITY_OPTIONS = ['P0', 'P1', 'P2'].map((p) => ({ label: p, value: p }));

/** 优先级 Tag 颜色：P0 红 / P1 橙 / P2 蓝 */
const priorityColor = (v?: string) =>
  v === 'P0' ? 'red' : v === 'P1' ? 'orange' : v === 'P2' ? 'blue' : 'default';

/** 评测用例管理（仅 ADMIN）：维护「问题 + 预期答案 + 期望召回文档」 */
export default function EvalCasesPage() {
  const [records, setRecords] = useState<EvalCase[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [loading, setLoading] = useState(false);
  const [group, setGroup] = useState<string | undefined>();
  const [source, setSource] = useState<string | undefined>();
  const [category, setCategory] = useState<string | undefined>();
  const [priority, setPriority] = useState<'P0' | 'P1' | 'P2' | undefined>();
  const [keyword, setKeyword] = useState('');
  const [groups, setGroups] = useState<string[]>([]);
  const [presets, setPresets] = useState<EvalGroupPreset[]>([]);
  const [stats, setStats] = useState<EvalCaseStats | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<EvalCase | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [detailRecord, setDetailRecord] = useState<EvalCase | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [form] = Form.useForm<CaseForm>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      // 列表与统计并行加载；统计失败不影响列表展示
      const [data, statData] = await Promise.all([
        evalApi.cases({
          group,
          source,
          category,
          priority,
          keyword: keyword || undefined,
          page,
          size,
        }),
        evalApi.caseStats().catch(() => null),
      ]);
      setRecords(data.records);
      setTotal(data.total);
      setStats(statData);
    } finally {
      setLoading(false);
    }
  }, [group, source, category, priority, keyword, page, size]);

  const loadGroups = useCallback(async () => {
    try {
      setGroups(await evalApi.groups());
    } catch {
      /* 忽略分组加载失败 */
    }
  }, []);

  const loadPresets = useCallback(async () => {
    try {
      setPresets(await evalApi.groupPresets());
    } catch {
      /* 忽略预设加载失败 */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    loadGroups();
    loadPresets();
  }, [loadGroups, loadPresets]);

  // 打开新增弹窗
  const openCreate = () => {
    setEditing(null);
    form.setFieldsValue({
      groupName: group ?? '通用',
      caseCode: '',
      category: undefined,
      priority: undefined,
      question: '',
      expectedAnswer: '',
      expectedDocs: '',
      enabled: true,
    });
    setModalOpen(true);
  };

  // 打开编辑弹窗
  const openEdit = (record: EvalCase) => {
    setEditing(record);
    form.setFieldsValue({
      groupName: record.groupName,
      caseCode: record.caseCode ?? '',
      category: record.category,
      priority: record.priority,
      question: record.question,
      expectedAnswer: record.expectedAnswer ?? '',
      expectedDocs: record.expectedDocs ?? '',
      enabled: record.enabled === 1,
    });
    setModalOpen(true);
  };

  // 打开详情抽屉
  const openDetail = (record: EvalCase) => {
    setDetailRecord(record);
    setDetailOpen(true);
  };

  // 提交保存
  const handleSave = async () => {
    const values = await form.validateFields();
    const payload: Partial<EvalCase> = {
      groupName: values.groupName,
      caseCode: values.caseCode || undefined,
      category: values.category || undefined,
      priority: values.priority,
      question: values.question,
      expectedAnswer: values.expectedAnswer,
      expectedDocs: values.expectedDocs,
      // 后端存 1/0，表单用布尔开关
      enabled: values.enabled ? 1 : 0,
    };
    if (editing) {
      await evalApi.updateCase(editing.id, payload);
      message.success('已更新用例');
    } else {
      // 人工录入的用例标记来源，便于与对话沉淀的用例区分
      await evalApi.createCase({ ...payload, source: 'manual' });
      message.success('已新增用例');
    }
    setModalOpen(false);
    load();
    loadPresets();
  };

  const handleDelete = async (id: number) => {
    await evalApi.deleteCase(id);
    message.success('已删除用例');
    load();
    loadPresets();
  };

  // 批量导入完成后刷新列表与统计
  const handleImported = () => {
    setImportOpen(false);
    load();
    loadPresets();
  };

  const priorityCount = (name: string): number | '-' =>
    stats ? (stats.byPriority.find((p) => p.name === name)?.count ?? 0) : '-';

  const columns: ColumnsType<EvalCase> = [
    {
      title: '用例编号',
      dataIndex: 'caseCode',
      width: 120,
      render: (v?: string) => v ?? '-',
    },
    {
      title: '分组',
      dataIndex: 'groupName',
      width: 110,
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: '分类',
      dataIndex: 'category',
      width: 90,
      render: (v?: string) => v ?? '-',
    },
    {
      title: '优先级',
      dataIndex: 'priority',
      width: 90,
      render: (v?: string) => (v ? <Tag color={priorityColor(v)}>{v}</Tag> : '-'),
    },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    { title: '预期答案', dataIndex: 'expectedAnswer', ellipsis: true, width: 240 },
    { title: '期望召回文档', dataIndex: 'expectedDocs', ellipsis: true, width: 200 },
    {
      title: '负责人',
      dataIndex: 'owner',
      width: 100,
      render: (v?: string) => v ?? '-',
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (v?: string) =>
        v === 'active' ? (
          <Tag color="green">启用</Tag>
        ) : v === 'deprecated' ? (
          <Tag>停用</Tag>
        ) : (
          '-'
        ),
    },
    {
      title: '操作',
      width: 180,
      render: (_, record) => (
        <Space>
          <Button size="small" onClick={() => openDetail(record)}>
            详情
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该用例？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card
      title="评测用例集"
      extra={
        <Space wrap>
          <Select
            style={{ width: 140 }}
            placeholder="全部分组"
            allowClear
            value={group}
            onChange={(v) => {
              setGroup(v);
              setPage(1);
            }}
            options={groups.map((g) => ({ label: g, value: g }))}
          />
          <Select
            style={{ width: 130 }}
            placeholder="全部来源"
            allowClear
            value={source}
            onChange={(v) => {
              setSource(v);
              setPage(1);
            }}
            options={[
              { label: '人工录入', value: 'manual' },
              { label: '对话沉淀', value: 'chat' },
            ]}
          />
          <Select
            style={{ width: 130 }}
            placeholder="全部分类"
            allowClear
            value={category}
            onChange={(v) => {
              setCategory(v);
              setPage(1);
            }}
            options={CATEGORY_OPTIONS}
          />
          <Select
            style={{ width: 120 }}
            placeholder="全部优先级"
            allowClear
            value={priority}
            onChange={(v) => {
              setPriority(v);
              setPage(1);
            }}
            options={PRIORITY_OPTIONS}
          />
          <Input.Search
            placeholder="搜索问题关键词"
            allowClear
            onSearch={(v) => {
              setKeyword(v);
              setPage(1);
            }}
          />
          <Button icon={<UploadOutlined />} onClick={() => setImportOpen(true)}>
            批量导入
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            新增用例
          </Button>
        </Space>
      }
    >
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col flex="auto">
          <Card size="small">
            <Statistic title="总用例数" value={stats ? stats.total : '-'} />
          </Card>
        </Col>
        <Col flex="auto">
          <Card size="small">
            <Statistic title="P0 用例" value={priorityCount('P0')} valueStyle={{ color: '#cf1322' }} />
          </Card>
        </Col>
        <Col flex="auto">
          <Card size="small">
            <Statistic title="P1 用例" value={priorityCount('P1')} valueStyle={{ color: '#d46b08' }} />
          </Card>
        </Col>
        <Col flex="auto">
          <Card size="small">
            <Statistic title="P2 用例" value={priorityCount('P2')} valueStyle={{ color: '#1677ff' }} />
          </Card>
        </Col>
        <Col flex="auto">
          <Card size="small">
            <Statistic title="分组数" value={stats ? stats.byGroup.length : '-'} />
          </Card>
        </Col>
      </Row>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="用例分组怎么用？"
        description={
          <Space direction="vertical" size={4} style={{ width: '100%' }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              分组 = 业务场景。评测时按分组执行，可定位「哪一类问题退化了」；分组通过率会进入质量仪表盘。
              点击下方分组可直接筛选用例。
            </Typography.Text>
            <Space wrap size={[8, 8]}>
              {groups.map((g) => (
                <Tooltip key={g} title={presets.find((p) => p.name === g)?.description || '按分组筛选用例'}>
                  <Tag
                    color="blue"
                    style={{ cursor: 'pointer', marginInlineEnd: 0 }}
                    onClick={() => {
                      setGroup(g);
                      setPage(1);
                    }}
                  >
                    {g}
                  </Tag>
                </Tooltip>
              ))}
            </Space>
          </Space>
        }
      />
      <Table
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={records}
        scroll={{ x: 1400 }}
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

      <Modal
        title={editing ? '编辑用例' : '新增用例'}
        open={modalOpen}
        onOk={handleSave}
        onCancel={() => setModalOpen(false)}
        okText="保存"
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          <Form.Item name="groupName" label="业务分组">
            <Select
              placeholder="选择或输入分组"
              options={groups.map((g) => ({ label: g, value: g }))}
              mode="tags"
              maxCount={1}
            />
          </Form.Item>
          <Form.Item name="caseCode" label="用例编号">
            <Input placeholder="如：EC-FUNC-001，留空由系统生成" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Select placeholder="选择分类" allowClear options={CATEGORY_OPTIONS} />
          </Form.Item>
          <Form.Item name="priority" label="优先级">
            <Select placeholder="选择优先级" allowClear options={PRIORITY_OPTIONS} />
          </Form.Item>
          <Form.Item
            name="question"
            label="问题"
            rules={[{ required: true, message: '请填写问题' }]}
          >
            <Input.TextArea rows={3} placeholder="如：DL/T 645 通信超时如何排查？" />
          </Form.Item>
          <Form.Item name="expectedAnswer" label="预期标准答案（用于 BLEU / ROUGE）">
            <Input.TextArea rows={4} placeholder="参考答案，留空则不算文本相似度指标" />
          </Form.Item>
          <Form.Item
            name="expectedDocs"
            label="期望召回文档（用于 Recall@k / MRR）"
            extra="多个文件名用逗号分隔，如：DL-T645协议.docx, 电表检定规程.pdf"
          >
            <Input placeholder="文件名，逗号分隔" />
          </Form.Item>
          <Form.Item name="enabled" label="参与评测" valuePropName="checked">
            <Switch checkedChildren="启用" unCheckedChildren="停用" />
          </Form.Item>
        </Form>
      </Modal>

      <CaseImportModal open={importOpen} onClose={() => setImportOpen(false)} onImported={handleImported} />

      <CaseDetailDrawer record={detailRecord} open={detailOpen} onClose={() => setDetailOpen(false)} />
    </Card>
  );
}
