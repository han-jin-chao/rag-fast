import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Card,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  message,
} from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../api';
import type { EvalCase } from '../api/types';

interface CaseForm {
  groupName: string;
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: boolean;
}

/** 评测用例管理（仅 ADMIN）：维护「问题 + 预期答案 + 期望召回文档」 */
export default function EvalCasesPage() {
  const [records, setRecords] = useState<EvalCase[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [loading, setLoading] = useState(false);
  const [group, setGroup] = useState<string | undefined>();
  const [keyword, setKeyword] = useState('');
  const [groups, setGroups] = useState<string[]>([]);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<EvalCase | null>(null);
  const [form] = Form.useForm<CaseForm>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await evalApi.cases({ group, keyword: keyword || undefined, page, size });
      setRecords(data.records);
      setTotal(data.total);
    } finally {
      setLoading(false);
    }
  }, [group, keyword, page, size]);

  const loadGroups = useCallback(async () => {
    try {
      setGroups(await evalApi.groups());
    } catch {
      /* 忽略分组加载失败 */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  // 打开新增弹窗
  const openCreate = () => {
    setEditing(null);
    form.setFieldsValue({
      groupName: group ?? '通用',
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
      question: record.question,
      expectedAnswer: record.expectedAnswer ?? '',
      expectedDocs: record.expectedDocs ?? '',
      enabled: record.enabled === 1,
    });
    setModalOpen(true);
  };

  // 提交保存
  const handleSave = async () => {
    const values = await form.validateFields();
    const payload = {
      groupName: values.groupName,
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
      await evalApi.createCase(payload);
      message.success('已新增用例');
    }
    setModalOpen(false);
    load();
  };

  const handleDelete = async (id: number) => {
    await evalApi.deleteCase(id);
    message.success('已删除用例');
    load();
  };

  const columns: ColumnsType<EvalCase> = [
    {
      title: '分组',
      dataIndex: 'groupName',
      width: 110,
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    { title: '预期答案', dataIndex: 'expectedAnswer', ellipsis: true, width: 260 },
    { title: '期望召回文档', dataIndex: 'expectedDocs', ellipsis: true, width: 220 },
    {
      title: '参与评测',
      dataIndex: 'enabled',
      width: 90,
      render: (v: number) =>
        v === 1 ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>,
    },
    { title: '创建时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 140,
      render: (_, record) => (
        <Space>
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
        <Space>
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
          <Input.Search
            placeholder="搜索问题关键词"
            allowClear
            onSearch={(v) => {
              setKeyword(v);
              setPage(1);
            }}
          />
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            新增用例
          </Button>
        </Space>
      }
    >
      <Table
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={records}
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
    </Card>
  );
}
