import { useState } from 'react';
import { Button, Descriptions, Input, Space, Tag, message } from 'antd';
import { guardAnswer, verifyAnswer } from '../../../api/guardViz';
import type { GuardAnswerResult, VerifyResult } from '../../../api/guardViz';
import { EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import { errMsg } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

/** 防幻觉校验：引用校验 → 句子支撑 → 数字校验 → 拒答判定，四层任一不通过即判定不可信 */
export default function RagGuardVerifySection() {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [contextText, setContextText] = useState('');
  const [loading, setLoading] = useState(false);
  const [verify, setVerify] = useState<VerifyResult | null>(null);
  const [guarded, setGuarded] = useState<GuardAnswerResult | null>(null);

  const buildPayload = () => ({
    question: question.trim(),
    answer,
    contexts: contextText
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean),
  });

  const handleVerify = async () => {
    if (!answer.trim()) {
      message.warning('请输入待校验的回答');
      return;
    }
    setLoading(true);
    try {
      setVerify(await verifyAnswer(buildPayload()));
      setGuarded(null);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  };

  const handleGuard = async () => {
    if (!answer.trim()) {
      message.warning('请输入待校验的回答');
      return;
    }
    setLoading(true);
    try {
      setGuarded(await guardAnswer(buildPayload()));
      setVerify(null);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.stack}>
      <SectionCard title="防幻觉校验" description="填写问题、回答与检索上下文，按四层规则判定回答是否可信">
        <div className={styles.form}>
          <TextArea rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="用户问题" />
          <TextArea
            rows={3}
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder="待校验的回答（可含 [来源:xxx] 引用）"
          />
          <TextArea
            rows={3}
            value={contextText}
            onChange={(e) => setContextText(e.target.value)}
            placeholder="检索到的上下文（每行一段）"
          />
          <div className={styles.formActions}>
            <Button type="primary" loading={loading} onClick={() => void handleVerify()}>
              校验
            </Button>
            <Button loading={loading} onClick={() => void handleGuard()}>
              生成最终答案
            </Button>
          </div>
        </div>
      </SectionCard>

      {verify ? (
        <SectionCard title="校验结果">
          <Descriptions bordered size="small" column={{ xs: 1, md: 2 }}>
            <Descriptions.Item label="faithful">
              {verify.faithful ? <StatusTag tone="success">通过</StatusTag> : <StatusTag tone="error">未通过</StatusTag>}
            </Descriptions.Item>
            <Descriptions.Item label="score">
              {verify.score == null ? '—' : formatDecimal(verify.score, 3)}
            </Descriptions.Item>
            <Descriptions.Item label="是否 blocked" span={2}>
              {verify.faithful === false ? (
                <StatusTag tone="error">blocked（已降级拒答）</StatusTag>
              ) : (
                <StatusTag tone="success">未 blocked</StatusTag>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="unsupported_sentences" span={2}>
              {verify.unsupported_sentences?.length ? (
                <Space size={[4, 4]} wrap>
                  {verify.unsupported_sentences.map((s, i) => (
                    <StatusTag key={i} tone="error">
                      {s}
                    </StatusTag>
                  ))}
                </Space>
              ) : (
                '—'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="数字校验" span={2}>
              <Space size={[4, 4]} wrap>
                <span>总数 {verify.checks?.number?.total ?? '—'}</span>
                <span>
                  无出处：
                  {verify.checks?.number?.unsupported?.length ? (
                    <StatusTag tone="error">{verify.checks.number.unsupported.join(', ')}</StatusTag>
                  ) : (
                    '无'
                  )}
                </span>
                <span>score {verify.checks?.number?.score ?? '—'}</span>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="拒答判定" span={2}>
              <Space size={[4, 4]} wrap>
                <span>
                  上下文无关：
                  {verify.checks?.refusal?.context_irrelevant ? (
                    <StatusTag tone="warning">是</StatusTag>
                  ) : (
                    '否'
                  )}
                </span>
                <span>
                  未拒答违规：
                  {verify.checks?.refusal?.violation ? <StatusTag tone="error">是</StatusTag> : '否'}
                </span>
                <span>问题-上下文重叠：{verify.checks?.refusal?.question_context_overlap ?? '—'}</span>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="引用校验" span={2}>
              {verify.citations_ok === false ? (
                <StatusTag tone="error">存在无效引用</StatusTag>
              ) : (
                <StatusTag tone="success">引用有效</StatusTag>
              )}
            </Descriptions.Item>
          </Descriptions>
        </SectionCard>
      ) : guarded ? (
        <SectionCard title="最终答案">
          <Descriptions bordered size="small" column={{ xs: 1, md: 1 }}>
            <Descriptions.Item label="是否降级">
              {guarded.blocked ? (
                <StatusTag tone="error">blocked（已拒答）</StatusTag>
              ) : (
                <StatusTag tone="success">未 blocked</StatusTag>
              )}
            </Descriptions.Item>
            {guarded.reason ? (
              <Descriptions.Item label="原因">{guarded.reason}</Descriptions.Item>
            ) : null}
            <Descriptions.Item label="答案">{guarded.answer || '—'}</Descriptions.Item>
          </Descriptions>
        </SectionCard>
      ) : (
        <SectionCard>
          <EmptyState title="填写回答与上下文后点击「校验」或「生成最终答案」" />
        </SectionCard>
      )}
    </div>
  );
}
