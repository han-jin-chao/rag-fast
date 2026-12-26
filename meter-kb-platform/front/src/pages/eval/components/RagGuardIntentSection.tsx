import { useState } from 'react';
import { Button, Descriptions, Input, Space, Tag, message } from 'antd';
import { classifyIntent } from '../../../api/guardViz';
import type { IntentResult } from '../../../api/guardViz';
import { EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import { errMsg } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

/** 意图识别：单轮问题 → intent / confidence / signals / 改写后 query */
export default function RagGuardIntentSection() {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [intent, setIntent] = useState<IntentResult | null>(null);

  const handleIntent = async () => {
    if (!question.trim()) {
      message.warning('请输入问题');
      return;
    }
    setLoading(true);
    try {
      setIntent(await classifyIntent(question.trim()));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.stack}>
      <SectionCard title="意图识别" description="输入用户问题，输出命中意图、置信度与改写后 query">
        <div className={styles.form}>
          <TextArea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <div className={styles.formActions}>
            <Button type="primary" loading={loading} onClick={() => void handleIntent()}>
              识别意图
            </Button>
          </div>
        </div>
      </SectionCard>

      {intent ? (
        <SectionCard title="识别结果">
          <Descriptions bordered size="small" column={{ xs: 1, md: 2 }}>
            <Descriptions.Item label="intent">
              <StatusTag tone="info">{intent.intent || '—'}</StatusTag>
            </Descriptions.Item>
            <Descriptions.Item label="confidence">
              {intent.confidence == null ? '—' : formatDecimal(intent.confidence, 3)}
            </Descriptions.Item>
            <Descriptions.Item label="source" span={2}>
              {intent.source || '—'}
            </Descriptions.Item>
            <Descriptions.Item label="signals" span={2}>
              {intent.signals?.length ? (
                <Space size={[4, 4]} wrap>
                  {intent.signals.map((s, i) => (
                    <Tag key={i}>{s}</Tag>
                  ))}
                </Space>
              ) : (
                '—'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="改写后 query" span={2}>
              <code className={styles.code}>{intent.rewritten_query || '—'}</code>
            </Descriptions.Item>
          </Descriptions>
        </SectionCard>
      ) : (
        <SectionCard>
          <EmptyState title="输入问题后点击「识别意图」" />
        </SectionCard>
      )}
    </div>
  );
}
