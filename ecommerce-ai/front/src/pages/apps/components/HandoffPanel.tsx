import { useEffect, useState } from 'react';
import { Button, Form, Input, InputNumber, Popconfirm, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import { useIsMobile } from '../../../theme/responsive';
import { csApi } from '../../../api';
import type { CsHandoff } from '../../../api/types';
import styles from './csPanels.module.css';

interface HandoffForm {
  conversationId: number;
  reason?: string;
}

const STATUS_TONE: Record<string, StatusTone> = {
  PENDING: 'warning',
  ACCEPTED: 'info',
  FINISHED: 'success',
  ABANDONED: 'neutral',
};

/** 人工接管：发起转人工 + 待接入队列（接入 / 完成 / 放弃） */
export default function HandoffPanel() {
  const isMobile = useIsMobile();
  const [queue, setQueue] = useState<CsHandoff[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);
  const [form] = Form.useForm<HandoffForm>();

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
    const values = await form.validateFields();
    try {
      await csApi.requestHandoff({ conversationId: values.conversationId, reason: values.reason });
      message.success('已发起转人工');
      form.resetFields();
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

  const columns: ColumnsType<CsHandoff> = [
    { title: '会话ID', dataIndex: 'conversationId', key: 'conversationId', width: 110 },
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '原因', dataIndex: 'reason', key: 'reason', ellipsis: true },
    { title: '排队等级', dataIndex: 'queueLevel', key: 'queueLevel', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (s?: string) => (
        <StatusTag tone={STATUS_TONE[s ?? ''] ?? 'neutral'}>{s ?? '-'}</StatusTag>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 200,
      render: (_: unknown, r: CsHandoff) => (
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

  return (
    <div className={styles.stack}>
      <SectionCard title="发起转人工">
        <Form form={form} layout={isMobile ? 'vertical' : 'inline'} className={styles.inlineForm}>
          <Form.Item
            name="conversationId"
            label="会话ID"
            rules={[{ required: true, message: '请输入会话ID' }]}
          >
            <InputNumber placeholder="会话ID" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item name="reason" label="原因">
            <Input placeholder="转人工原因" className={styles.fieldMd} />
          </Form.Item>
          <Form.Item className={styles.formAction}>
            <Button type="primary" onClick={submitHandoff} className={styles.touchBtn}>
              提交
            </Button>
          </Form.Item>
        </Form>
      </SectionCard>

      <SectionCard title="待接入队列" flush>
        <DataTable<CsHandoff>
          rowKey="id"
          loading={queueLoading}
          columns={columns}
          dataSource={queue}
          pagination={false}
          emptyText={<EmptyState title="暂无待接入会话" />}
          renderMobileCard={(r) => (
            <div className={styles.mCard}>
              <div className={styles.mCardHead}>
                <span className={styles.mCardTitle}>会话 #{r.conversationId}</span>
                <StatusTag tone={STATUS_TONE[r.status ?? ''] ?? 'neutral'}>{r.status ?? '-'}</StatusTag>
              </div>
              <div className={styles.mCardMeta}>
                用户ID：{r.userId}
                {r.reason ? ` · ${r.reason}` : ''}
              </div>
              {r.queueLevel !== undefined && r.queueLevel !== null ? (
                <div className={styles.mCardMeta}>排队等级：{r.queueLevel}</div>
              ) : null}
            </div>
          )}
          mobileActions={(r) => (
            <Space size={8} wrap>
              <Button
                type="primary"
                size="small"
                className={styles.touchBtn}
                onClick={() => acceptHandoff(r.id)}
              >
                接入
              </Button>
              <Button
                size="small"
                className={styles.touchBtn}
                onClick={() => finishHandoff(r.id)}
              >
                完成
              </Button>
              <Popconfirm title="确认放弃该接管请求？" onConfirm={() => abandonHandoff(r.id)}>
                <Button size="small" danger className={styles.touchBtn}>
                  放弃
                </Button>
              </Popconfirm>
            </Space>
          )}
        />
      </SectionCard>
    </div>
  );
}
