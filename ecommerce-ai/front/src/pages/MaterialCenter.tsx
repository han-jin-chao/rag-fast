import { useEffect, useState } from 'react';
import {
  Alert,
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
  Tabs,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { matApi } from '../api';
import type { MatGrant, MatTag } from '../api/types';

type TagForm = {
  tagName: string;
  tagType?: string;
};

type GrantForm = {
  assetId: number;
  granteeType: string;
  granteeId?: number;
  permission: string;
  expireTime?: string;
};

interface SearchForm {
  keyword?: string;
  category?: string;
}

interface GenerateForm {
  assetId?: number;
  genType: string;
  prompt: string;
}

const GRANTEE_TYPE_OPTIONS = [
  { label: '用户', value: 'USER' },
  { label: '部门', value: 'DEPT' },
  { label: '全部', value: 'ALL' },
];

const PERMISSION_OPTIONS = [
  { label: '查看', value: 'VIEW' },
  { label: '编辑', value: 'EDIT' },
];

const GEN_TYPE_OPTIONS = [
  { label: '文案', value: 'COPY' },
  { label: '规格', value: 'SPEC' },
  { label: '脚本', value: 'SCRIPT' },
];

/** AI 素材管理：标签管理 / 授权管理 / 素材检索与生成 */
export default function MaterialCenter() {
  // ---------- 标签管理 ----------
  const [tags, setTags] = useState<MatTag[]>([]);
  const [tagLoading, setTagLoading] = useState(false);
  const [tagModal, setTagModal] = useState(false);
  const [tagSubmitting, setTagSubmitting] = useState(false);
  const [editingTag, setEditingTag] = useState<MatTag | null>(null);
  const [tagForm] = Form.useForm<TagForm>();

  const loadTags = async () => {
    setTagLoading(true);
    try {
      setTags(await matApi.tags());
    } catch {
      // 拦截器已提示
    } finally {
      setTagLoading(false);
    }
  };

  useEffect(() => {
    loadTags();
  }, []);

  const openCreateTag = () => {
    setEditingTag(null);
    tagForm.resetFields();
    setTagModal(true);
  };

  const openEditTag = (r: MatTag) => {
    setEditingTag(r);
    tagForm.setFieldsValue({ tagName: r.tagName, tagType: r.tagType });
    setTagModal(true);
  };

  const submitTag = async () => {
    const values = await tagForm.validateFields();
    setTagSubmitting(true);
    try {
      if (editingTag) {
        await matApi.updateTag(editingTag.id, values);
        message.success('已更新标签');
      } else {
        await matApi.createTag({ tagName: values.tagName, tagType: values.tagType });
        message.success('已创建标签');
      }
      setTagModal(false);
      loadTags();
    } catch {
      // 校验或请求失败
    } finally {
      setTagSubmitting(false);
    }
  };

  const removeTag = async (id: number) => {
    try {
      await matApi.removeTag(id);
      message.success('已删除标签');
      loadTags();
    } catch {
      // 拦截器已提示
    }
  };

  const tagColumns: ColumnsType<MatTag> = [
    { title: '标签名', dataIndex: 'tagName', key: 'tagName' },
    { title: '类型', dataIndex: 'tagType', key: 'tagType', width: 160, render: (v?: string) => v ?? '-' },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEditTag(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(r.id)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // ---------- 授权管理 ----------
  const [grantForm] = Form.useForm<GrantForm>();
  const [grants, setGrants] = useState<MatGrant[]>([]);
  const [grantLoading, setGrantLoading] = useState(false);

  const loadGrants = async () => {
    setGrantLoading(true);
    try {
      setGrants(await matApi.grants());
    } catch {
      // 拦截器已提示
    } finally {
      setGrantLoading(false);
    }
  };

  useEffect(() => {
    loadGrants();
  }, []);

  const submitGrant = async () => {
    const values = await grantForm.validateFields();
    try {
      await matApi.grant(values);
      message.success('已授权');
      grantForm.resetFields();
      loadGrants();
    } catch {
      // 拦截器已提示
    }
  };

  const removeGrant = async (id: number) => {
    try {
      await matApi.removeGrant(id);
      message.success('已删除授权');
      loadGrants();
    } catch {
      // 拦截器已提示
    }
  };

  const grantColumns: ColumnsType<MatGrant> = [
    { title: '素材ID', dataIndex: 'assetId', key: 'assetId', width: 100 },
    { title: '授权对象类型', dataIndex: 'granteeType', key: 'granteeType', width: 140 },
    { title: '对象ID', dataIndex: 'granteeId', key: 'granteeId', width: 100, render: (v?: number) => v ?? '-' },
    { title: '权限', dataIndex: 'permission', key: 'permission', width: 100 },
    { title: '过期时间', dataIndex: 'expireTime', key: 'expireTime', width: 180, render: (v?: string) => v ?? '-' },
    {
      title: '操作',
      key: 'action',
      width: 100,
      render: (_, r) => (
        <Popconfirm title="确认删除该授权？" onConfirm={() => removeGrant(r.id)}>
          <Button type="link" size="small" danger>
            删除
          </Button>
        </Popconfirm>
      ),
    },
  ];

  // ---------- 素材检索与生成 ----------
  const [searchForm] = Form.useForm<SearchForm>();
  const [searchRows, setSearchRows] = useState<Record<string, unknown>[]>([]);
  const [searchTotal, setSearchTotal] = useState(0);
  const [searchPage, setSearchPage] = useState(1);
  const [searchLoading, setSearchLoading] = useState(false);

  const loadSearch = async (p = 1, values?: SearchForm) => {
    setSearchLoading(true);
    try {
      const data = await matApi.search({
        page: p,
        size: 10,
        keyword: values?.keyword || undefined,
        category: values?.category || undefined,
      });
      setSearchRows(data.records);
      setSearchTotal(data.total);
      setSearchPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setSearchLoading(false);
    }
  };

  const doSearch = async () => {
    const values = await searchForm.validateFields();
    loadSearch(1, values);
  };

  const searchColumns: ColumnsType<Record<string, unknown>> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 90, render: (v: unknown) => String(v ?? '-') },
    { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true, render: (v: unknown) => String(v ?? '-') },
    { title: '分类', dataIndex: 'category', key: 'category', width: 140, render: (v: unknown) => String(v ?? '-') },
    { title: '状态', dataIndex: 'status', key: 'status', width: 120, render: (v: unknown) => String(v ?? '-') },
  ];

  const [generateForm] = Form.useForm<GenerateForm>();
  const [genResult, setGenResult] = useState<string>('');
  const [generating, setGenerating] = useState(false);

  const submitGenerate = async () => {
    const values = await generateForm.validateFields();
    setGenerating(true);
    try {
      const res = await matApi.generate({
        assetId: values.assetId,
        genType: values.genType,
        prompt: values.prompt,
      });
      setGenResult(res.resultText ?? '');
      message.success('生成完成');
    } catch {
      // 拦截器已提示
    } finally {
      setGenerating(false);
    }
  };

  const tabItems = [
    {
      key: 'tags',
      label: '标签管理',
      children: (
        <Card
          size="small"
          title="素材标签"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreateTag}>
              新增标签
            </Button>
          }
        >
          <Table<MatTag>
            rowKey="id"
            loading={tagLoading}
            dataSource={tags}
            columns={tagColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无标签" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'grants',
      label: '授权管理',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card size="small" title="新增授权">
            <Form form={grantForm} layout="inline">
              <Form.Item name="assetId" label="素材ID" rules={[{ required: true, message: '请输入素材ID' }]}>
                <InputNumber placeholder="素材ID" style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="granteeType" label="对象类型" rules={[{ required: true, message: '请选择对象类型' }]}>
                <Select options={GRANTEE_TYPE_OPTIONS} style={{ width: 120 }} placeholder="对象类型" />
              </Form.Item>
              <Form.Item name="granteeId" label="对象ID">
                <InputNumber placeholder="对象ID" style={{ width: 140 }} />
              </Form.Item>
              <Form.Item name="permission" label="权限" rules={[{ required: true, message: '请选择权限' }]}>
                <Select options={PERMISSION_OPTIONS} style={{ width: 120 }} placeholder="权限" />
              </Form.Item>
              <Form.Item name="expireTime" label="过期时间">
                <Input placeholder="如 2026-12-31" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={submitGrant}>
                  提交
                </Button>
              </Form.Item>
            </Form>
          </Card>
          <Card size="small" title="授权列表">
            <Table<MatGrant>
              rowKey="id"
              loading={grantLoading}
              dataSource={grants}
              columns={grantColumns}
              pagination={false}
              locale={{ emptyText: <Empty description="暂无授权" /> }}
            />
          </Card>
        </Space>
      ),
    },
    {
      key: 'search',
      label: '素材检索与生成',
      children: (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          <Card size="small" title="素材检索">
            <Form form={searchForm} layout="inline">
              <Form.Item name="keyword" label="关键词">
                <Input placeholder="关键词" style={{ width: 200 }} />
              </Form.Item>
              <Form.Item name="category" label="分类">
                <Input placeholder="分类" style={{ width: 160 }} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={doSearch}>
                  检索
                </Button>
              </Form.Item>
            </Form>
            <Table<Record<string, unknown>>
              rowKey={(r) => String(r.id ?? Math.random())}
              loading={searchLoading}
              dataSource={searchRows}
              columns={searchColumns}
              pagination={{
                current: searchPage,
                pageSize: 10,
                total: searchTotal,
                showTotal: (t) => `共 ${t} 条`,
                onChange: (p) => loadSearch(p),
              }}
              locale={{ emptyText: <Empty description="暂无素材" /> }}
            />
          </Card>
          <Card size="small" title="AI 生成">
            <Form form={generateForm} layout="vertical">
              <Form.Item name="assetId" label="素材ID">
                <InputNumber placeholder="素材ID" style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item name="genType" label="生成类型" rules={[{ required: true, message: '请选择生成类型' }]}>
                <Select options={GEN_TYPE_OPTIONS} placeholder="生成类型" />
              </Form.Item>
              <Form.Item name="prompt" label="提示词" rules={[{ required: true, message: '请输入提示词' }]}>
                <Input.TextArea rows={4} placeholder="描述要生成的内容" />
              </Form.Item>
              <Form.Item>
                <Button type="primary" loading={generating} onClick={submitGenerate}>
                  生成
                </Button>
              </Form.Item>
            </Form>
            {genResult ? (
              <Alert type="success" showIcon message="生成结果" description={genResult} style={{ marginTop: 12 }} />
            ) : null}
          </Card>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">AI 素材管理</span>
      </div>
      <Tabs items={tabItems} />

      <Modal
        title={editingTag ? '编辑标签' : '新增标签'}
        open={tagModal}
        onCancel={() => setTagModal(false)}
        onOk={submitTag}
        confirmLoading={tagSubmitting}
        destroyOnClose
      >
        <Form form={tagForm} layout="vertical">
          <Form.Item name="tagName" label="标签名" rules={[{ required: true, message: '请输入标签名' }]}>
            <Input placeholder="标签名" />
          </Form.Item>
          <Form.Item name="tagType" label="类型">
            <Input placeholder="标签类型" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}