import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { materialApi } from '../api';
import type { MaterialItem } from '../api/types';

interface MaterialForm {
  mid?: string;
  model: string;
  kind: string;
  title: string;
  content: string;
}

const KIND_OPTIONS = [
  { label: '规格书', value: 'datasheet' },
  { label: '图片', value: 'image' },
  { label: '文案', value: 'copy' },
  { label: '其他', value: 'other' },
];

const KIND_COLOR: Record<string, string> = {
  datasheet: 'blue',
  image: 'green',
  copy: 'purple',
};

/** 素材库：素材 CRUD + 分类筛选 */
export default function Materials() {
  const [rows, setRows] = useState<MaterialItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [categories, setCategories] = useState<string[]>([]);
  const [category, setCategory] = useState<string>('');
  const [keyword, setKeyword] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [editing, setEditing] = useState<MaterialItem | null>(null);
  const [form] = Form.useForm<MaterialForm>();

  const load = async (p = 1, kw = keyword, cat = category) => {
    setLoading(true);
    try {
      const data = await materialApi.list({
        page: p,
        size: 10,
        keyword: kw || undefined,
        category: cat || undefined,
      });
      setRows(data.records);
      setTotal(data.total);
      setPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  const loadCategories = async () => {
    try {
      setCategories(await materialApi.categories());
    } catch {
      // 拦截器已提示
    }
  };

  useEffect(() => {
    load(1);
    loadCategories();
  }, []);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ kind: 'datasheet' });
    setModalOpen(true);
  };

  const openEdit = (r: MaterialItem) => {
    setEditing(r);
    form.setFieldsValue({
      mid: r.mid,
      model: r.model,
      kind: r.kind,
      title: r.title,
      content: r.content,
    });
    setModalOpen(true);
  };

  const submit = async () => {
    const values = await form.validateFields();
    setSubmitting(true);
    try {
      if (editing?.mid) {
        await materialApi.update(editing.mid, values);
        message.success('已更新');
      } else {
        await materialApi.create(values);
        message.success('已创建');
      }
      setModalOpen(false);
      load(page);
    } catch {
      // 校验或请求失败
    } finally {
      setSubmitting(false);
    }
  };

  const remove = async (r: MaterialItem) => {
    await materialApi.remove(r.mid);
    message.success('已删除');
    load(page);
  };

  const columns: ColumnsType<MaterialItem> = [
    { title: 'MID', dataIndex: 'mid', key: 'mid', width: 140 },
    { title: '型号', dataIndex: 'model', key: 'model', width: 140 },
    {
      title: '类型',
      dataIndex: 'kind',
      key: 'kind',
      width: 100,
      render: (k: string) => <Tag color={KIND_COLOR[k] ?? 'default'}>{k}</Tag>,
    },
    { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true },
    {
      title: '内容',
      dataIndex: 'content',
      key: 'content',
      ellipsis: true,
      render: (v: string) => <span style={{ color: '#595959' }}>{v}</span>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEdit(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该素材？" onConfirm={() => remove(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">素材库</span>
      </div>
      <Card className="enterprise-card">
        <Space style={{ marginBottom: 12 }} wrap>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            新建素材
          </Button>
          <Select
            value={category}
            onChange={(v) => {
              setCategory(v);
              load(1, keyword, v);
            }}
            options={[
              { label: '全部分类', value: '' },
              ...categories.map((c) => ({ label: c, value: c })),
            ]}
            style={{ width: 160 }}
          />
          <Input.Search
            allowClear
            placeholder="搜索标题 / 型号"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            onSearch={() => load(1)}
            style={{ width: 240 }}
          />
        </Space>
        <Table<MaterialItem>
          rowKey="mid"
          loading={loading}
          dataSource={rows}
          columns={columns}
          pagination={{
            current: page,
            pageSize: 10,
            total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p) => load(p),
          }}
          locale={{ emptyText: <Empty description="暂无素材" /> }}
        />
      </Card>

      <Modal
        title={editing ? '编辑素材' : '新建素材'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={submit}
        confirmLoading={submitting}
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          <Form.Item name="model" label="型号" rules={[{ required: true, message: '请输入型号' }]}>
            <Input placeholder="商品型号" />
          </Form.Item>
          <Form.Item name="kind" label="类型" rules={[{ required: true }]}>
            <Select options={KIND_OPTIONS} />
          </Form.Item>
          <Form.Item name="title" label="标题" rules={[{ required: true, message: '请输入标题' }]}>
            <Input placeholder="素材标题" />
          </Form.Item>
          <Form.Item name="content" label="内容">
            <Input.TextArea rows={5} placeholder="素材正文 / 描述" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
