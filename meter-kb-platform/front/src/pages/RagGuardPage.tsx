import { useCallback, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ScanOutlined } from '@ant-design/icons';
import {
  classifyIntent,
  confirmTerms,
  extractTerms,
  getCorpusReview,
  verifyAnswer,
  type CorpusReviewItem,
  type CorpusReviewResult,
  type IntentResult,
  type TermItem,
  type TermsResult,
  type VerifyResult,
} from '../api/guardViz';

const { TextArea } = Input;

/** 提取接口错误信息 */
function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 术语来源标签 */
function sourceTag(source?: string) {
  if (source === 'rule') return <Tag color="blue">rule</Tag>;
  if (source === 'human') return <Tag color="green">human</Tag>;
  return <Tag color="orange">{source || '—'}</Tag>;
}

/** 结论 verdict 标签 */
function verdictTag(verdict?: string) {
  if (verdict === 'pass') return <Tag color="green">pass</Tag>;
  if (verdict === 'warn') return <Tag color="orange">warn</Tag>;
  if (verdict === 'reject') return <Tag color="red">reject</Tag>;
  return <Tag>{verdict || '—'}</Tag>;
}

/** 单条术语的确认动作 */
interface TermDecision {
  action: 'confirm' | 'correct' | 'delete';
  term: string;
}

/** RAG 质检中心：意图识别 / 术语识别 / 防幻觉校验 / 语料审核 */
export default function RagGuardPage() {
  // a) 意图识别
  const [intentQuestion, setIntentQuestion] = useState('');
  const [intentLoading, setIntentLoading] = useState(false);
  const [intent, setIntent] = useState<IntentResult | null>(null);

  // b) 术语识别
  const [termsText, setTermsText] = useState('');
  const [termsLoading, setTermsLoading] = useState(false);
  const [termsResult, setTermsResult] = useState<TermsResult | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [decisions, setDecisions] = useState<Record<string, TermDecision>>({});
  const [confirming, setConfirming] = useState(false);
  const [confirmedTerms, setConfirmedTerms] = useState<TermItem[] | null>(null);

  // c) 防幻觉校验
  const [verifyQuestion, setVerifyQuestion] = useState('');
  const [verifyAnswerText, setVerifyAnswerText] = useState('');
  const [verifyContextText, setVerifyContextText] = useState('');
  const [verifyLoading, setVerifyLoading] = useState(false);
  const [verify, setVerify] = useState<VerifyResult | null>(null);

  // d) 语料审核
  const [scanning, setScanning] = useState(false);
  const [corpus, setCorpus] = useState<CorpusReviewResult | null>(null);

  /* ---------------- a) 意图识别 ---------------- */
  const handleIntent = async () => {
    if (!intentQuestion.trim()) {
      message.warning('请输入问题');
      return;
    }
    setIntentLoading(true);
    try {
      setIntent(await classifyIntent(intentQuestion.trim()));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setIntentLoading(false);
    }
  };

  /* ---------------- b) 术语识别 ---------------- */
  const handleExtract = async () => {
    if (!termsText.trim()) {
      message.warning('请输入待识别文本');
      return;
    }
    setTermsLoading(true);
    try {
      const data = await extractTerms(termsText.trim());
      setTermsResult(data);
      setConfirmedTerms(null);
      // 初始化确认动作
      const init: Record<string, TermDecision> = {};
      (data.terms ?? []).forEach((t) => {
        const key = t.term || '';
        init[key] = { action: 'confirm', term: t.term || '' };
      });
      setDecisions(init);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setTermsLoading(false);
    }
  };

  const openConfirmModal = () => {
    setModalOpen(true);
  };

  const handleConfirmSubmit = async () => {
    const terms = termsResult?.terms ?? [];
    setConfirming(true);
    try {
      const data = await confirmTerms({ terms, decisions });
      setConfirmedTerms(data.terms ?? []);
      setModalOpen(false);
      message.success('术语确认结果已提交');
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setConfirming(false);
    }
  };

  /* ---------------- c) 防幻觉校验 ---------------- */
  const handleVerify = async () => {
    if (!verifyAnswerText.trim()) {
      message.warning('请输入待校验的回答');
      return;
    }
    const contexts = verifyContextText
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean);
    setVerifyLoading(true);
    try {
      setVerify(
        await verifyAnswer({
          question: verifyQuestion.trim(),
          answer: verifyAnswerText,
          contexts,
        }),
      );
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setVerifyLoading(false);
    }
  };

  /* ---------------- d) 语料审核 ---------------- */
  const handleScan = useCallback(async () => {
    setScanning(true);
    try {
      setCorpus(await getCorpusReview());
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setScanning(false);
    }
  }, []);

  const summary = corpus?.summary;
  const corpusItems = summary?.items ?? [];

  /* ---------------- 表格列 ---------------- */
  const termColumns: ColumnsType<TermItem> = [
    { title: '术语', dataIndex: 'term', width: 180, render: (v: string) => v || '—' },
    { title: '类型', dataIndex: 'kind', width: 120, render: (v: string) => v || '—' },
    { title: '原文片段', dataIndex: 'matched', width: 140, render: (v: string) => v || '—' },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 100,
      render: (v: number | undefined) => (v == null ? '—' : Number(v).toFixed(2)),
    },
    { title: '来源', dataIndex: 'source', width: 120, render: (v: string) => sourceTag(v) },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => (v ? <Tag>{v}</Tag> : '—'),
    },
  ];

  const corpusColumns: ColumnsType<CorpusReviewItem> = [
    { title: '文件名', dataIndex: 'file_name', ellipsis: true, render: (v: string) => v || '—' },
    { title: '评分', dataIndex: 'score', width: 90, render: (v: number | undefined) => v ?? '—' },
    { title: 'verdict', dataIndex: 'verdict', width: 110, render: (v: string) => verdictTag(v) },
    {
      title: '问题列表',
      dataIndex: 'issues',
      render: (issues: CorpusReviewItem['issues']) =>
        issues && issues.length ? (
          <Space size={[4, 4]} wrap>
            {issues.map((it, i) => (
              <Tag key={i} color={it.level === 'error' ? 'red' : it.level === 'warn' ? 'orange' : 'blue'}>
                {it.detail || it.type}
              </Tag>
            ))}
          </Space>
        ) : (
          '—'
        ),
    },
  ];

  /* ---------------- 渲染 ---------------- */
  const intentTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card" title="意图识别">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={2}
            value={intentQuestion}
            onChange={(e) => setIntentQuestion(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <Button type="primary" loading={intentLoading} onClick={handleIntent}>
            识别意图
          </Button>
        </Space>
      </Card>

      {intent ? (
        <Card className="enterprise-card" title="识别结果">
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="intent">
              <Tag color="blue">{intent.intent || '—'}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="confidence">
              {intent.confidence == null ? '—' : Number(intent.confidence).toFixed(3)}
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
              <Typography.Text code>{intent.rewritten_query || '—'}</Typography.Text>
            </Descriptions.Item>
          </Descriptions>
        </Card>
      ) : (
        <Card className="enterprise-card">
          <Empty description="输入问题后点击「识别意图」" />
        </Card>
      )}
    </Space>
  );

  const termsTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card" title="术语识别">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={3}
            value={termsText}
            onChange={(e) => setTermsText(e.target.value)}
            placeholder="输入待识别文本，例如：DL/T 645 规约下 Err-02 表示…"
          />
          <Space>
            <Button type="primary" loading={termsLoading} onClick={handleExtract}>
              识别术语
            </Button>
            {termsResult?.needs_review ? (
              <Button onClick={openConfirmModal}>确认</Button>
            ) : null}
          </Space>
        </Space>
      </Card>

      {termsResult ? (
        <>
          <Alert
            type={termsResult.needs_review ? 'warning' : 'success'}
            showIcon
            message={
              termsResult.needs_review
                ? '存在低置信或候选术语，需要人工确认'
                : '术语均为规则高置信命中，无需人工确认'
            }
          />
          <Card className="enterprise-card" title={`识别到 ${termsResult.terms?.length ?? 0} 个术语`}>
            <Table
              rowKey={(r, i) => `${r.term}-${r.kind}-${i}`}
              size="small"
              columns={termColumns}
              dataSource={termsResult.terms ?? []}
              pagination={false}
              locale={{ emptyText: '未识别到术语' }}
            />
          </Card>
        </>
      ) : (
        <Card className="enterprise-card">
          <Empty description="输入文本后点击「识别术语」" />
        </Card>
      )}

      {confirmedTerms ? (
        <Card className="enterprise-card" title="确认结果">
          <Table
            rowKey={(r, i) => `${r.term}-${r.status}-${i}`}
            size="small"
            columns={termColumns}
            dataSource={confirmedTerms}
            pagination={false}
          />
        </Card>
      ) : null}

      {/* 确认弹窗 */}
      <Modal
        title="术语人工确认"
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleConfirmSubmit}
        confirmLoading={confirming}
        okText="提交"
        width={720}
        destroyOnClose
      >
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          {(termsResult?.terms ?? []).map((t) => {
            const key = t.term || '';
            const dec = decisions[key] ?? { action: 'confirm' as const, term: key };
            return (
              <Row key={key} gutter={8} align="middle">
                <Col flex="0 0 180px">
                  <Typography.Text>
                    {t.term} <Tag>{t.kind}</Tag>
                  </Typography.Text>
                </Col>
                <Col flex="0 0 120px">
                  <Select
                    size="small"
                    style={{ width: '100%' }}
                    value={dec.action}
                    onChange={(v) =>
                      setDecisions((prev) => ({ ...prev, [key]: { ...prev[key], action: v } }))
                    }
                    options={[
                      { value: 'confirm', label: '确认' },
                      { value: 'correct', label: '纠正' },
                      { value: 'delete', label: '删除' },
                    ]}
                  />
                </Col>
                <Col flex="auto">
                  <Input
                    size="small"
                    disabled={dec.action !== 'correct'}
                    value={dec.term}
                    onChange={(e) =>
                      setDecisions((prev) => ({
                        ...prev,
                        [key]: { ...prev[key], term: e.target.value },
                      }))
                    }
                    placeholder="纠正后的术语"
                  />
                </Col>
              </Row>
            );
          })}
        </Space>
      </Modal>
    </Space>
  );

  const verifyTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card" title="防幻觉校验">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={2}
            value={verifyQuestion}
            onChange={(e) => setVerifyQuestion(e.target.value)}
            placeholder="用户问题"
          />
          <TextArea
            rows={3}
            value={verifyAnswerText}
            onChange={(e) => setVerifyAnswerText(e.target.value)}
            placeholder="待校验的回答（可含 [来源:xxx] 引用）"
          />
          <TextArea
            rows={3}
            value={verifyContextText}
            onChange={(e) => setVerifyContextText(e.target.value)}
            placeholder="检索到的上下文（每行一段）"
          />
          <Button type="primary" loading={verifyLoading} onClick={handleVerify}>
            校验
          </Button>
        </Space>
      </Card>

      {verify ? (
        <Card className="enterprise-card" title="校验结果">
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="faithful">
              {verify.faithful ? (
                <Tag color="green">通过</Tag>
              ) : (
                <Tag color="red">未通过</Tag>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="score">
              {verify.score == null ? '—' : Number(verify.score).toFixed(3)}
            </Descriptions.Item>
            <Descriptions.Item label="是否 blocked" span={2}>
              {verify.faithful === false ? (
                <Tag color="red">blocked（已降级拒答）</Tag>
              ) : (
                <Tag color="green">未 blocked</Tag>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="unsupported_sentences" span={2}>
              {verify.unsupported_sentences?.length ? (
                <Space size={[4, 4]} wrap>
                  {verify.unsupported_sentences.map((s, i) => (
                    <Tag key={i} color="red">
                      {s}
                    </Tag>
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
                  无出处:{' '}
                  {verify.checks?.number?.unsupported?.length ? (
                    <Tag color="red">{verify.checks.number.unsupported.join(', ')}</Tag>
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
                  上下文无关:{' '}
                  {verify.checks?.refusal?.context_irrelevant ? (
                    <Tag color="orange">是</Tag>
                  ) : (
                    '否'
                  )}
                </span>
                <span>
                  未拒答违规:{' '}
                  {verify.checks?.refusal?.violation ? (
                    <Tag color="red">是</Tag>
                  ) : (
                    '否'
                  )}
                </span>
                <span>
                  问题-上下文重叠:{' '}
                  {verify.checks?.refusal?.question_context_overlap ?? '—'}
                </span>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="引用校验" span={2}>
              {verify.citations_ok === false ? (
                <Tag color="red">存在无效引用</Tag>
              ) : (
                <Tag color="green">引用有效</Tag>
              )}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      ) : (
        <Card className="enterprise-card">
          <Empty description="填写回答与上下文后点击「校验」" />
        </Card>
      )}
    </Space>
  );

  const corpusTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        className="enterprise-card"
        title="语料审核"
        extra={
          <Button
            type="primary"
            icon={<ScanOutlined />}
            loading={scanning}
            onClick={handleScan}
          >
            扫描知识库
          </Button>
        }
      >
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          对知识库目录逐文件做质量审核（空文件 / 乱码 / 重复 / 敏感信息 / 标题层级等），按评分给出 pass / warn / reject 结论。
        </Typography.Text>
      </Card>

      {summary ? (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="总数" value={summary.total ?? 0} />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="通过" value={summary.passed ?? 0} valueStyle={{ color: '#52c41a' }} />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="警告" value={summary.warned ?? 0} valueStyle={{ color: '#faad14' }} />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="拒绝" value={summary.rejected ?? 0} valueStyle={{ color: '#ff4d4f' }} />
              </Card>
            </Col>
          </Row>

          <Card className="enterprise-card" title={`逐文件明细（${corpusItems.length}）`}>
            <Table
              rowKey={(r, i) => `${r.file_name}-${i}`}
              size="small"
              columns={corpusColumns}
              dataSource={corpusItems}
              pagination={corpusItems.length > 20 ? { pageSize: 20 } : false}
              scroll={{ x: 'max-content' }}
              locale={{ emptyText: '知识库目录为空' }}
            />
          </Card>
        </>
      ) : (
        <Card className="enterprise-card">
          <Empty description="点击「扫描知识库」开始审核" />
        </Card>
      )}
    </Space>
  );

  const items = useMemo(
    () => [
      { key: 'intent', label: '意图识别', children: intentTab },
      { key: 'terms', label: '术语识别', children: termsTab },
      { key: 'verify', label: '防幻觉校验', children: verifyTab },
      { key: 'corpus', label: '语料审核', children: corpusTab },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [
      intent,
      intentLoading,
      intentQuestion,
      termsResult,
      termsLoading,
      termsText,
      modalOpen,
      decisions,
      confirming,
      confirmedTerms,
      verify,
      verifyLoading,
      verifyAnswerText,
      verifyContextText,
      verifyQuestion,
      corpus,
      scanning,
    ],
  );

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* 顶部说明 */}
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">RAG 质检中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            意图识别 / 术语识别 / 防幻觉校验 / 语料审核，覆盖 RAG 全链路质量把控。
          </Typography.Text>
        </Space>
      </Card>

      <Alert
        type="info"
        showIcon
        message="四层防幻觉"
        description="引用校验 → 句子支撑 → 数字校验 → 拒答判定：四层任一不通过即判定不可信，触发降级拒答（blocked）。"
      />

      <Card className="enterprise-card">
        <Tabs items={items} />
      </Card>
    </Space>
  );
}
