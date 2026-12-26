import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tabs,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons';
import { matApi } from '../../api';
import type { MatGrant, MatTag } from '../../api/types';
import { DataTable, EmptyState, PageContainer, SectionCard } from '../../components/ui';
import styles from './MaterialCenterPage.module.css';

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
export default function MaterialCenterPage() {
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
    {
      title: '类型',
      dataIndex: 'tagType',
      key: 'tagType',
      width: 160,
      render: (v?: string) => v ?? '-',
    },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => openEditTag(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(r.id)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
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
    {
      title: '对象ID',
      dataIndex: 'granteeId',
      key: 'granteeId',
      width: 100,
      render: (v?: number) => v ?? '-',
    },
    { title: '权限', dataIndex: 'permission', key: 'permission', width: 100 },
    {
      title: '过期时间',
      dataIndex: 'expireTime',
      key: 'expireTime',
      width: 180,
      render: (v?: string) => v ?? '-',
    },
    {
      title: '操作',
      key: 'action',
      width: 110,
      render: (_, r) => (
        <Popconfirm title="确认删除该授权？" onConfirm={() => removeGrant(r.id)}>
          <Button type="link" size="small" danger icon={<DeleteOutlined />}>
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
    {
      title: '标题',
      dataIndex: 'title',
      key: 'title',
      ellipsis: true,
      render: (v: unknown) => String(v ?? '-'),
    },
    {
      title: '分类',
      dataIndex: 'category',
      key: 'category',
      width: 140,
      render: (v: unknown) => String(v ?? '-'),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (v: unknown) => String(v ?? '-'),
    },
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
        <SectionCard
          title="素材标签"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreateTag}>
              新增标签
            </Button>
          }
        >
          <DataTable<MatTag>
            columns={tagColumns}
            dataSource={tags}
            rowKey="id"
            loading={tagLoading}
            emptyText={<EmptyState title="暂无标签" description="点击「新增标签」创建素材标签。" />}
          />
        </SectionCard>
      ),
    },
    {
      key: 'grants',
      label: '授权管理',
      children: (
        <Space direction="vertical" size="middle" className={styles.fieldBlock}>
          <SectionCard title="新增授权">
            <Form form={grantForm} layout="inline" autoComplete="off">
              <Form.Item
                name="assetId"
                label="素材ID"
                rules={[{ required: true, message: '请输入素材ID' }]}
              >
                <InputNumber placeholder="素材ID" className={styles.fieldSm} />
              </Form.Item>
              <Form.Item
                name="granteeType"
                label="对象类型"
                rules={[{ required: true, message: '请选择对象类型' }]}
              >
                <Select
                  options={GRANTEE_TYPE_OPTIONS}
                  className={styles.fieldXs}
                  placeholder="对象类型"
                />
              </Form.Item>
              <Form.Item name="granteeId" label="对象ID">
                <InputNumber placeholder="对象ID" className={styles.fieldSm} />
              </Form.Item>
              <Form.Item
                name="permission"
                label="权限"
                rules={[{ required: true, message: '请选择权限' }]}
              >
                <Select
                  options={PERMISSION_OPTIONS}
                  className={styles.fieldXs}
                  placeholder="权限"
                />
              </Form.Item>
              <Form.Item name="expireTime" label="过期时间">
                <Input placeholder="如 2026-12-31" className={styles.fieldDate} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={submitGrant}>
                  提交
                </Button>
              </Form.Item>
            </Form>
          </SectionCard>
          <SectionCard title="授权列表">
            <DataTable<MatGrant>
              columns={grantColumns}
              dataSource={grants}
              rowKey="id"
              loading={grantLoading}
              emptyText={<EmptyState title="暂无授权" description="通过上方表单为素材新增授权。" />}
            />
          </SectionCard>
        </Space>
      ),
    },
    {
      key: 'search',
      label: '素材检索与生成',
      children: (
        <Space direction="vertical" size="middle" className={styles.fieldBlock}>
          <SectionCard title="素材检索">
            <Form form={searchForm} layout="inline" autoComplete="off">
              <Form.Item name="keyword" label="关键词">
                <Input placeholder="关键词" className={styles.fieldDate} />
              </Form.Item>
              <Form.Item name="category" label="分类">
                <Input placeholder="分类" className={styles.fieldSm} />
              </Form.Item>
              <Form.Item>
                <Button type="primary" onClick={doSearch}>
                  检索
                </Button>
              </Form.Item>
            </Form>
            <DataTable<Record<string, unknown>>
              columns={searchColumns}
              dataSource={searchRows}
              rowKey={(r) => String(r.id ?? '')}
              loading={searchLoading}
              pagination={{
                current: searchPage,
                pageSize: 10,
                total: searchTotal,
                showTotal: (t) => `共 ${t} 条`,
                onChange: (p) => loadSearch(p),
              }}
              emptyText={<EmptyState title="暂无素材" description="输入关键词后点击「检索」。" />}
            />
          </SectionCard>
          <SectionCard title="AI 生成">
            <Form form={generateForm} layout="vertical" autoComplete="off">
              <Form.Item name="assetId" label="素材ID">
                <InputNumber placeholder="素材ID" className={styles.fieldBlock} />
              </Form.Item>
              <Form.Item
                name="genType"
                label="生成类型"
                rules={[{ required: true, message: '请选择生成类型' }]}
              >
                <Select options={GEN_TYPE_OPTIONS} placeholder="生成类型" />
              </Form.Item>
              <Form.Item
                name="prompt"
                label="提示词"
                rules={[{ required: true, message: '请输入提示词' }]}
              >
                <Input.TextArea rows={4} placeholder="描述要生成的内容" />
              </Form.Item>
              <Form.Item>
                <Button type="primary" loading={generating} onClick={submitGenerate}>
                  生成
                </Button>
              </Form.Item>
            </Form>
            {genResult ? (
              <Alert
                type="success"
                showIcon
                message="生成结果"
                description={<div className={styles.resultBox}>{genResult}</div>}
              />
            ) : null}
          </SectionCard>
        </Space>
      ),
    },
  ];

  return (
    <PageContainer title="素材标签与生成" description="管理素材标签与授权，检索素材并用 AI 生成销售内容。">
      <Tabs items={tabItems} />

      <Modal
        title={editingTag ? '编辑标签' : '新增标签'}
        open={tagModal}
        onCancel={() => setTagModal(false)}
        onOk={submitTag}
        confirmLoading={tagSubmitting}
        destroyOnHidden
      >
        <Form form={tagForm} layout="vertical">
          <Form.Item
            name="tagName"
            label="标签名"
            rules={[{ required: true, message: '请输入标签名' }]}
          >
            <Input placeholder="标签名" />
          </Form.Item>
          <Form.Item name="tagType" label="类型">
            <Input placeholder="标签类型" />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
}
