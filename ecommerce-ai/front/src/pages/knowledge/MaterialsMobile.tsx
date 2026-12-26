import { useEffect, useState } from 'react';
import { Button, Form, Input, Modal, Pagination, Popconfirm, Select, message } from 'antd';
import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons';
import { materialApi } from '../../api';
import type { MaterialItem } from '../../api/types';
import { EmptyState, FilterBar, PageContainer, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import styles from './MaterialsMobile.module.css';

/** 表单模型：与 materialApi.create / update 入参对齐 */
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

const KIND_LABEL: Record<string, string> = {
  datasheet: '规格书',
  image: '图片',
  copy: '文案',
  other: '其他',
};

const KIND_TONE: Record<string, StatusTone> = {
  datasheet: 'info',
  image: 'success',
  copy: 'warning',
  other: 'neutral',
};

/** 素材库（移动端）：单列 / 双列自适应卡片 + 触控友好操作 */
export default function MaterialsMobile() {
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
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

  const resetFilters = () => {
    setCategory('');
    setKeyword('');
    load(1, '', '');
  };

  return (
    <PageContainer
      title="素材库"
      description="维护商品型号对应的规格书、图片、文案等销售素材。"
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
          新建素材
        </Button>
      }
    >
      <div className={styles.filterWrap}>
        <FilterBar
          renderFields={() => (
            <>
              <Select
                value={category}
                onChange={(v: string) => {
                  setCategory(v);
                  load(1, keyword, v);
                }}
                options={[
                  { label: '全部分类', value: '' },
                  ...categories.map((c) => ({ label: c, value: c })),
                ]}
                className={styles.filterField}
                aria-label="素材分类"
              />
              <Input
                allowClear
                placeholder="搜索标题 / 型号"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onPressEnter={() => load(1)}
                className={styles.filterField}
                aria-label="搜索关键词"
              />
            </>
          )}
          onSearch={() => load(1)}
          onReset={resetFilters}
        />
      </div>

      {loading && rows.length === 0 ? <div className={styles.hint}>加载中…</div> : null}

      {!loading && rows.length === 0 ? (
        <EmptyState title="暂无素材" description="点击右上角「新建素材」创建第一条销售素材。" />
      ) : null}

      <div className={styles.grid}>
        {rows.map((r) => (
          <article key={r.mid} className={styles.card}>
            <div className={styles.cardHead}>
              <span className={styles.cardTitle}>{r.title}</span>
              <StatusTag tone={KIND_TONE[r.kind] ?? 'neutral'}>
                {KIND_LABEL[r.kind] ?? r.kind}
              </StatusTag>
            </div>
            <div className={styles.meta}>
              <span className="mono">{r.mid}</span>
              <span>{r.model}</span>
            </div>
            <p className={r.content ? styles.content : `${styles.content} ${styles.contentEmpty}`}>
              {r.content || '暂无内容'}
            </p>
            <div className={styles.actions}>
              <Button icon={<EditOutlined />} onClick={() => openEdit(r)}>
                编辑
              </Button>
              <Popconfirm title="确认删除该素材？" onConfirm={() => remove(r)}>
                <Button danger icon={<DeleteOutlined />}>
                  删除
                </Button>
              </Popconfirm>
            </div>
          </article>
        ))}
      </div>

      {total > 10 ? (
        <Pagination
          className={styles.pager}
          current={page}
          pageSize={10}
          total={total}
          onChange={(p) => load(p)}
          showSizeChanger={false}
          showLessItems
        />
      ) : null}

      <Modal
        title={editing ? '编辑素材' : '新建素材'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={submit}
        confirmLoading={submitting}
        destroyOnHidden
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
    </PageContainer>
  );
}
