import { useState } from 'react';
import { Button, Form, Input, InputNumber, Select, Space, message } from 'antd';
import { EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { useIsMobile } from '../../../theme/responsive';
import { csApi } from '../../../api';
import type { CsSatisfaction } from '../../../api/types';
import styles from './csPanels.module.css';

interface SatisfactionForm {
  conversationId: number;
  score: number;
  tag?: string;
  comment?: string;
}

const SCORE_OPTIONS = [
  { label: '1 分', value: 1 },
  { label: '2 分', value: 2 },
  { label: '3 分', value: 3 },
  { label: '4 分', value: 4 },
  { label: '5 分', value: 5 },
];

/** 满意度：提交评分 + 按会话查询结果 */
export default function SatisfactionPanel() {
  const isMobile = useIsMobile();
  const [form] = Form.useForm<SatisfactionForm>();
  const [result, setResult] = useState<CsSatisfaction | null>(null);
  const [queryConvId, setQueryConvId] = useState<number | undefined>(undefined);

  const submitSatisfaction = async () => {
    const values = await form.validateFields();
    try {
      const res = await csApi.submitSatisfaction({
        conversationId: values.conversationId,
        score: values.score,
        tag: values.tag,
        comment: values.comment,
      });
      message.success('满意度已提交');
      setResult(res);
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
      setResult(res);
    } catch {
      // 拦截器已提示
    }
  };

  return (
    <div className={styles.stack}>
      <SectionCard title="提交满意度">
        <Form form={form} layout={isMobile ? 'vertical' : 'inline'} className={styles.inlineForm}>
          <Form.Item
            name="conversationId"
            label="会话ID"
            rules={[{ required: true, message: '请输入会话ID' }]}
          >
            <InputNumber placeholder="会话ID" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item name="score" label="评分" rules={[{ required: true, message: '请选择评分' }]}>
            <Select options={SCORE_OPTIONS} placeholder="1-5 分" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item name="tag" label="标签">
            <Input placeholder="满意度标签" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item name="comment" label="评论">
            <Input placeholder="评论内容" className={styles.fieldMd} />
          </Form.Item>
          <Form.Item className={styles.formAction}>
            <Button type="primary" onClick={submitSatisfaction} className={styles.touchBtn}>
              提交
            </Button>
          </Form.Item>
        </Form>
      </SectionCard>

      <SectionCard title="按会话查询满意度">
        <Space wrap className={styles.queryRow}>
          <Input
            placeholder="会话ID"
            value={queryConvId ?? ''}
            onChange={(e) => {
              const v = e.target.value.trim();
              setQueryConvId(v ? Number(v) : undefined);
            }}
            className={styles.fieldSm}
          />
          <Button type="primary" onClick={querySatisfaction} className={styles.touchBtn}>
            查询
          </Button>
        </Space>
        {result ? (
          <div className={styles.resultBox}>
            <div className={styles.resultRow}>
              <span className={styles.resultLabel}>会话ID</span>
              <span className={styles.resultValue}>{result.conversationId}</span>
            </div>
            <div className={styles.resultRow}>
              <span className={styles.resultLabel}>评分</span>
              <span className={styles.resultValue}>
                <StatusTag tone="warning">{result.score}</StatusTag>
              </span>
            </div>
            <div className={styles.resultRow}>
              <span className={styles.resultLabel}>标签</span>
              <span className={styles.resultValue}>{result.tag ?? '-'}</span>
            </div>
            <div className={styles.resultRow}>
              <span className={styles.resultLabel}>评论</span>
              <span className={styles.resultValue}>{result.comment ?? '-'}</span>
            </div>
          </div>
        ) : (
          <EmptyState title="暂无满意度数据" />
        )}
      </SectionCard>
    </div>
  );
}
