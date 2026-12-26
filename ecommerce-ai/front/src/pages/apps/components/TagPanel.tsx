import { useState } from 'react';
import { Button, Form, Input, InputNumber, Popconfirm, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard } from '../../../components/ui';
import { useIsMobile } from '../../../theme/responsive';
import { csApi } from '../../../api';
import type { CsTag } from '../../../api/types';
import styles from './csPanels.module.css';

interface TagForm {
  conversationId: number;
  tagName: string;
}

/** 会话标签：添加标签 + 按会话加载 / 删除 */
export default function TagPanel() {
  const isMobile = useIsMobile();
  const [form] = Form.useForm<TagForm>();
  const [tags, setTags] = useState<CsTag[]>([]);
  const [convId, setConvId] = useState<number | undefined>(undefined);

  const loadTagsByConv = async (conversationId: number) => {
    try {
      setTags(await csApi.tags(conversationId));
    } catch {
      // 拦截器已提示
    }
  };

  const loadTags = async () => {
    if (convId === undefined) {
      message.warning('请输入会话ID');
      return;
    }
    try {
      setTags(await csApi.tags(convId));
    } catch {
      // 拦截器已提示
    }
  };

  const addTag = async () => {
    const values = await form.validateFields();
    try {
      await csApi.addTag({ conversationId: values.conversationId, tagName: values.tagName });
      message.success('已添加标签');
      setConvId(values.conversationId);
      form.resetFields();
      loadTagsByConv(values.conversationId);
    } catch {
      // 拦截器已提示
    }
  };

  const removeTag = async (id: number) => {
    try {
      await csApi.removeTag(id);
      message.success('已删除标签');
      if (convId !== undefined) loadTagsByConv(convId);
    } catch {
      // 拦截器已提示
    }
  };

  const columns: ColumnsType<CsTag> = [
    { title: '标签', dataIndex: 'tagName', key: 'tagName' },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_: unknown, r: CsTag) => (
        <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(r.id)}>
          <Button type="link" size="small" danger>
            删除
          </Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <div className={styles.stack}>
      <SectionCard title="添加标签">
        <Form form={form} layout={isMobile ? 'vertical' : 'inline'} className={styles.inlineForm}>
          <Form.Item
            name="conversationId"
            label="会话ID"
            rules={[{ required: true, message: '请输入会话ID' }]}
          >
            <InputNumber placeholder="会话ID" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item
            name="tagName"
            label="标签名"
            rules={[{ required: true, message: '请输入标签名' }]}
          >
            <Input placeholder="标签名" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item className={styles.formAction}>
            <Button type="primary" onClick={addTag} className={styles.touchBtn}>
              添加
            </Button>
          </Form.Item>
        </Form>
      </SectionCard>

      <SectionCard title="会话标签列表">
        <Space wrap className={styles.queryRow}>
          <Input
            placeholder="会话ID"
            value={convId ?? ''}
            onChange={(e) => {
              const v = e.target.value.trim();
              setConvId(v ? Number(v) : undefined);
            }}
            className={styles.fieldSm}
          />
          <Button type="primary" onClick={loadTags} className={styles.touchBtn}>
            加载
          </Button>
        </Space>
        <DataTable<CsTag>
          rowKey="id"
          columns={columns}
          dataSource={tags}
          pagination={false}
          emptyText={<EmptyState title="暂无标签" />}
          mobileActions={(r) => (
            <Popconfirm title="确认删除该标签？" onConfirm={() => removeTag(r.id)}>
              <Button size="small" danger className={styles.touchBtn}>
                删除
              </Button>
            </Popconfirm>
          )}
        />
      </SectionCard>
    </div>
  );
}
