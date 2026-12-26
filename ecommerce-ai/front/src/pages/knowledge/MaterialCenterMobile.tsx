import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Pagination,
  Popconfirm,
  Select,
  Tabs,
  message,
} from 'antd';
import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons';
import { matApi } from '../../api';
import type { MatGrant, MatTag } from '../../api/types';
import { EmptyState, PageContainer, SectionCard } from '../../components/ui';
import styles from './MaterialCenterMobile.module.css';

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

/** AI 素材管理（移动端）：标签 / 授权 / 检索与生成，卡片列表 + 触控友好操作 */
export default function MaterialCenterMobile() {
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

  // ---------- 素材检索与生成 ----------
  const [searchForm] = Form.useForm<SearchForm>();
  const [searchRows, setSearchRows] = useState<Record<string, unknown>[]>([]);
  const [searchTotal, setSearchTotal] = useState(0);
  const [searchPage, setSearchPage] = useState(1);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searched, setSearched] = useState(false);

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
      setSearched(true);
    }
  };

  const doSearch = async () => {
    const values = await searchForm.validateFields();
    loadSearch(1, values);
  };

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

  const tagTab = (
    <div>
      <Button
        type="primary"
        block
        icon={<PlusOutlined />}
        className={styles.addBtn}
        onClick={openCreateTag}
      >
        新增标签
      </Button>
      {tagLoading && tags.length === 0 ? <div className={styles.hint}>加载中…</div> : null}
      {!tagLoading && tags.length === 0 ? (
        <EmptyState title="暂无标签" description="点击「新增标签」创建素材标签。" />
      ) : null}
      <div className={styles.list}>
        {tags.map((t) => (
          <div key={t.id} className={styles.card}>
            <div className={styles.cardHead}>
              <span className={styles.cardTitle}>{t.tagName}</span>
              <span className={styles.tagType}>{t.tagType || '未分类'}</span>
            </div>
            <div className={styles.actions}>
              <Button icon={<EditOutlined />} onClick={() => openEditTag(t)}>
                编辑
              </Button>
              <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(t.id)}>
                <Button danger icon={<DeleteOutlined />}>
                  删除
                </Button>
              </Popconfirm>
            </div>
          </div>
        ))}
      </div>
    </div>
  );

  const grantTab = (
    <div className={styles.stack}>
      <SectionCard title="新增授权">
        <Form form={grantForm} layout="vertical" autoComplete="off">
          <Form.Item
            name="assetId"
            label="素材ID"
            rules={[{ required: true, message: '请输入素材ID' }]}
          >
            <InputNumber placeholder="素材ID" className={styles.block} />
          </Form.Item>
          <Form.Item
            name="granteeType"
            label="对象类型"
            rules={[{ required: true, message: '请选择对象类型' }]}
          >
            <Select options={GRANTEE_TYPE_OPTIONS} placeholder="对象类型" />
          </Form.Item>
          <Form.Item name="granteeId" label="对象ID">
            <InputNumber placeholder="对象ID" className={styles.block} />
          </Form.Item>
          <Form.Item
            name="permission"
            label="权限"
            rules={[{ required: true, message: '请选择权限' }]}
          >
            <Select options={PERMISSION_OPTIONS} placeholder="权限" />
          </Form.Item>
          <Form.Item name="expireTime" label="过期时间">
            <Input placeholder="如 2026-12-31" />
          </Form.Item>
          <div className={styles.formActions}>
            <Button type="primary" block onClick={submitGrant}>
              提交
            </Button>
          </div>
        </Form>
      </SectionCard>

      <div>
        <div className={styles.sectionLabel}>授权列表</div>
        {grantLoading && grants.length === 0 ? <div className={styles.hint}>加载中…</div> : null}
        {!grantLoading && grants.length === 0 ? (
          <EmptyState title="暂无授权" description="通过上方表单为素材新增授权。" />
        ) : null}
        <div className={styles.list}>
          {grants.map((g) => (
            <div key={g.id} className={styles.card}>
              <div className={styles.cardHead}>
                <span className={styles.cardTitle}>素材 #{g.assetId}</span>
                <span className={styles.tagType}>{g.permission || '-'}</span>
              </div>
              <div className={styles.kv}>
                <div>
                  <div className={styles.kvLabel}>对象类型</div>
                  <div className={styles.kvValue}>{g.granteeType || '-'}</div>
                </div>
                <div>
                  <div className={styles.kvLabel}>对象ID</div>
                  <div className={styles.kvValue}>{g.granteeId ?? '-'}</div>
                </div>
                <div>
                  <div className={styles.kvLabel}>过期时间</div>
                  <div className={styles.kvValue}>{g.expireTime || '-'}</div>
                </div>
              </div>
              <div className={styles.actions}>
                <Popconfirm title="确认删除该授权？" onConfirm={() => removeGrant(g.id)}>
                  <Button danger icon={<DeleteOutlined />}>
                    删除
                  </Button>
                </Popconfirm>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );

  const searchTab = (
    <div className={styles.stack}>
      <SectionCard title="素材检索">
        <Form form={searchForm} layout="vertical" autoComplete="off">
          <Form.Item name="keyword" label="关键词">
            <Input placeholder="关键词" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Input placeholder="分类" />
          </Form.Item>
          <div className={styles.formActions}>
            <Button type="primary" block onClick={doSearch}>
              检索
            </Button>
          </div>
        </Form>
        {searchLoading ? <div className={styles.hint}>检索中…</div> : null}
        {!searchLoading && searched && searchRows.length === 0 ? (
          <EmptyState title="未检索到素材" description="换个关键词或分类再试试。" />
        ) : null}
        <div className={styles.list}>
          {searchRows.map((r, index) => (
            <div key={String(r.id ?? index)} className={styles.card}>
              <div className={styles.cardHead}>
                <span className={styles.cardTitle}>{String(r.title ?? '未命名素材')}</span>
                <span className={styles.tagType}>{String(r.status ?? '-')}</span>
              </div>
              <div className={styles.kv}>
                <div>
                  <div className={styles.kvLabel}>ID</div>
                  <div className={styles.kvValue}>{String(r.id ?? '-')}</div>
                </div>
                <div>
                  <div className={styles.kvLabel}>分类</div>
                  <div className={styles.kvValue}>{String(r.category ?? '-')}</div>
                </div>
              </div>
            </div>
          ))}
        </div>
        {searchTotal > 10 ? (
          <Pagination
            className={styles.pager}
            current={searchPage}
            pageSize={10}
            total={searchTotal}
            onChange={(p) => loadSearch(p)}
            showSizeChanger={false}
            showLessItems
          />
        ) : null}
      </SectionCard>

      <SectionCard title="AI 生成">
        <Form form={generateForm} layout="vertical" autoComplete="off">
          <Form.Item name="assetId" label="素材ID">
            <InputNumber placeholder="素材ID" className={styles.block} />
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
          <div className={styles.formActions}>
            <Button type="primary" block loading={generating} onClick={submitGenerate}>
              生成
            </Button>
          </div>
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
    </div>
  );

  const tabItems = [
    { key: 'tags', label: '标签', children: tagTab },
    { key: 'grants', label: '授权', children: grantTab },
    { key: 'search', label: '检索与生成', children: searchTab },
  ];

  return (
    <PageContainer title="素材标签与生成" description="管理素材标签与授权，检索素材并用 AI 生成内容。">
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
