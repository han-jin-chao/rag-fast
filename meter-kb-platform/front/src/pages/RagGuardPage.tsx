import { useCallback, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Collapse,
  Descriptions,
  Divider,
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
  classifyIntentV2,
  compressContext,
  compressText,
  confirmTerms,
  extractTerms,
  getCorpusReview,
  getIntentTaxonomy,
  rewriteQuery,
  rewriteRetrieve,
  verifyAnswer,
  type CompressContextResult,
  type CompressResult,
  type CorpusReviewItem,
  type CorpusReviewResult,
  type IntentResult,
  type IntentSpec,
  type IntentTaxonomyResult,
  type IntentV2Result,
  type RewriteResult,
  type RewriteRetrieveResult,
  type RewriteVariant,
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

  // e) 上下文压缩
  const [compressInput, setCompressInput] = useState('');
  const [compressTool, setCompressTool] = useState('');
  const [compressKind, setCompressKind] = useState('text');
  const [compressLoading, setCompressLoading] = useState(false);
  const [compress, setCompress] = useState<CompressResult | null>(null);
  const [ctxRetrieval, setCtxRetrieval] = useState('');
  const [ctxTool, setCtxTool] = useState('');
  const [ctxHistory, setCtxHistory] = useState('');
  const [ctxBudget, setCtxBudget] = useState('24000');
  const [ctxLoading, setCtxLoading] = useState(false);
  const [ctxResult, setCtxResult] = useState<CompressContextResult | null>(null);

  // f) 查询改写
  const [rewriteQuestion, setRewriteQuestion] = useState('');
  const [rewriteLoading, setRewriteLoading] = useState(false);
  const [rewrite, setRewrite] = useState<RewriteResult | null>(null);
  const [retrieveLoading, setRetrieveLoading] = useState(false);
  const [retrieve, setRetrieve] = useState<RewriteRetrieveResult | null>(null);

  // g) 意图体系
  const [taxonomyLoading, setTaxonomyLoading] = useState(false);
  const [taxonomy, setTaxonomy] = useState<IntentTaxonomyResult | null>(null);
  const [v2Question, setV2Question] = useState('');
  const [v2Loading, setV2Loading] = useState(false);
  const [v2, setV2] = useState<IntentV2Result | null>(null);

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

  /* ---------------- e) 上下文压缩 ---------------- */
  const handleCompress = async () => {
    if (!compressInput.trim()) {
      message.warning('请输入待压缩内容');
      return;
    }
    setCompressLoading(true);
    try {
      setCompress(
        await compressText({
          text: compressInput,
          tool: compressTool.trim() || undefined,
          kind: compressKind,
        }),
      );
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setCompressLoading(false);
    }
  };

  const handleCompressContext = async () => {
    setCtxLoading(true);
    try {
      setCtxResult(
        await compressContext({
          retrieval: ctxRetrieval || undefined,
          tool: ctxTool || undefined,
          history: ctxHistory || undefined,
          totalBudget: Number(ctxBudget) || undefined,
        }),
      );
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setCtxLoading(false);
    }
  };

  /* ---------------- f) 查询改写 ---------------- */
  const handleRewrite = async () => {
    if (!rewriteQuestion.trim()) {
      message.warning('请输入问题');
      return;
    }
    setRewriteLoading(true);
    setRetrieve(null);
    try {
      setRewrite(await rewriteQuery({ question: rewriteQuestion.trim() }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRewriteLoading(false);
    }
  };

  const handleRetrieve = async () => {
    if (!rewriteQuestion.trim()) {
      message.warning('请输入问题');
      return;
    }
    setRetrieveLoading(true);
    try {
      setRetrieve(await rewriteRetrieve({ question: rewriteQuestion.trim() }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRetrieveLoading(false);
    }
  };

  /* ---------------- g) 意图体系 ---------------- */
  const handleLoadTaxonomy = async () => {
    setTaxonomyLoading(true);
    try {
      setTaxonomy(await getIntentTaxonomy());
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setTaxonomyLoading(false);
    }
  };

  const handleIntentV2 = async () => {
    if (!v2Question.trim()) {
      message.warning('请输入问题');
      return;
    }
    setV2Loading(true);
    try {
      setV2(await classifyIntentV2(v2Question.trim()));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setV2Loading(false);
    }
  };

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

  const rewriteColumns: ColumnsType<RewriteVariant> = [
    { title: '路径', dataIndex: 'path', width: 160, render: (v: string) => v || '—' },
    {
      title: '改写后 query',
      dataIndex: 'query',
      render: (v: string) => <Typography.Text code>{v || '—'}</Typography.Text>,
    },
  ];

  const taxonomyColumns: ColumnsType<IntentSpec> = [
    { title: '类别', dataIndex: 'key', width: 130, render: (v: string) => (v ? <Tag color="blue">{v}</Tag> : '—') },
    { title: '名称', dataIndex: 'name', width: 120, render: (v: string) => v || '—' },
    { title: '定义', dataIndex: 'definition', ellipsis: true, render: (v: string) => v || '—' },
    {
      title: '触发词',
      dataIndex: 'triggers',
      width: 220,
      render: (v: string[]) =>
        v?.length ? (
          <Space size={[4, 4]} wrap>
            {v.map((t, i) => (
              <Tag key={i}>{t}</Tag>
            ))}
          </Space>
        ) : (
          '—'
        ),
    },
    { title: '动作', dataIndex: 'action', width: 160, render: (v: string) => v || '—' },
    {
      title: '是否检索',
      dataIndex: 'needs_retrieval',
      width: 90,
      render: (v: boolean) => (v ? <Tag color="green">是</Tag> : <Tag>否</Tag>),
    },
    { title: '优先级', dataIndex: 'priority', width: 80, render: (v: number) => v ?? '—' },
  ];

  const rankedColumns: ColumnsType<{ file_name?: string; score?: number }> = [
    { title: '文件名', dataIndex: 'file_name', ellipsis: true, render: (v: string) => v || '—' },
    {
      title: '分数',
      dataIndex: 'score',
      width: 120,
      render: (v: number | undefined) => (v == null ? '—' : Number(v).toFixed(4)),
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

  const compressTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="六级分层压缩"
        description="L0 原样 → L1 清洗 → L2 结构化 → L3 摘要 → L4 缓存 → L5 子 Agent。关键阈值：软限 4000 / 硬限 12000 / 总预算 24000 / 单工具 6000 / 摘要 1200 / 子 Agent 40000 / 返回 800。"
      />

      <Card className="enterprise-card" title="单段压缩">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={4}
            value={compressInput}
            onChange={(e) => setCompressInput(e.target.value)}
            placeholder="输入待压缩内容（工具返回 / 检索片段 / 历史对话等）"
          />
          <Space wrap>
            <Input
              style={{ width: 220 }}
              value={compressTool}
              onChange={(e) => setCompressTool(e.target.value)}
              placeholder="tool 名称（可选）"
            />
            <Select
              style={{ width: 140 }}
              value={compressKind}
              onChange={setCompressKind}
              options={[
                { value: 'text', label: 'text' },
                { value: 'html', label: 'html' },
                { value: 'md', label: 'md' },
              ]}
            />
            <Button type="primary" loading={compressLoading} onClick={handleCompress}>
              压缩
            </Button>
          </Space>
        </Space>
      </Card>

      {compress ? (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="原始字符" value={compress.original_chars ?? 0} />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic title="压缩后" value={compress.compressed_chars ?? 0} />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic
                  title="压缩比"
                  value={compress.ratio == null ? 0 : Number(compress.ratio)}
                  precision={2}
                  suffix="×"
                />
              </Card>
            </Col>
            <Col xs={24} sm={12} lg={6}>
              <Card className="enterprise-card" size="small">
                <Statistic
                  title="命中层级"
                  valueRender={() => <Tag color="blue">{compress.level || '—'}</Tag>}
                />
              </Card>
            </Col>
          </Row>

          <Card className="enterprise-card" title="压缩结果">
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              {compress.cache_id ? (
                <Space>
                  <Typography.Text type="secondary">cache_id：</Typography.Text>
                  <Tag color="green">{compress.cache_id}</Tag>
                </Space>
              ) : null}
              <Collapse
                items={[
                  {
                    key: 'text',
                    label: '压缩后文本（点击展开）',
                    children: (
                      <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', marginBottom: 0 }}>
                        {compress.text || '—'}
                      </Typography.Paragraph>
                    ),
                  },
                ]}
              />
              {compress.notes?.length ? (
                <div>
                  <Typography.Text type="secondary">notes：</Typography.Text>
                  <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>
                    {compress.notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </Space>
          </Card>
        </>
      ) : (
        <Card className="enterprise-card">
          <Empty description="输入内容后点击「压缩」" />
        </Card>
      )}

      <Card className="enterprise-card" title="整体装配">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={2}
            value={ctxRetrieval}
            onChange={(e) => setCtxRetrieval(e.target.value)}
            placeholder="retrieval（检索结果）"
          />
          <TextArea
            rows={2}
            value={ctxTool}
            onChange={(e) => setCtxTool(e.target.value)}
            placeholder="tool（工具返回）"
          />
          <TextArea
            rows={2}
            value={ctxHistory}
            onChange={(e) => setCtxHistory(e.target.value)}
            placeholder="history（历史对话）"
          />
          <Space>
            <Input
              style={{ width: 200 }}
              value={ctxBudget}
              onChange={(e) => setCtxBudget(e.target.value)}
              placeholder="总预算"
              addonBefore="总预算"
            />
            <Button type="primary" loading={ctxLoading} onClick={handleCompressContext}>
              装配压缩
            </Button>
          </Space>
        </Space>

        {ctxResult ? (
          <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
            <Space wrap>
              <Tag color="blue">预算 {ctxResult.budget ?? '—'}</Tag>
              <Tag color="cyan">合计字符 {ctxResult.total_chars ?? '—'}</Tag>
              {ctxResult.within_budget ? (
                <Tag color="green">within_budget</Tag>
              ) : (
                <Tag color="red">超出预算</Tag>
              )}
            </Space>
            {ctxResult.texts ? (
              <Table
                rowKey={(r) => r.part}
                size="small"
                pagination={false}
                columns={[
                  { title: '部分', dataIndex: 'part', width: 160 },
                  { title: '压缩后长度', dataIndex: 'len', width: 120 },
                  {
                    title: '内容',
                    dataIndex: 'content',
                    render: (v: string) => (
                      <Typography.Text code style={{ whiteSpace: 'pre-wrap' }}>
                        {v || '—'}
                      </Typography.Text>
                    ),
                  },
                ]}
                dataSource={Object.entries(ctxResult.texts).map(([part, content]) => ({
                  part,
                  len: (content || '').length,
                  content,
                }))}
              />
            ) : null}
          </Space>
        ) : null}
      </Card>
    </Space>
  );

  const rewriteTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="五路改写 + 精确查询保护"
        description="五路改写：normalize / expand / decompose / hyde / synonym。精确查询保护：型号、Err 码、规约号、hex、引号串不改写。"
      />

      <Card className="enterprise-card" title="查询改写">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={2}
            value={rewriteQuestion}
            onChange={(e) => setRewriteQuestion(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <Space>
            <Button type="primary" loading={rewriteLoading} onClick={handleRewrite}>
              改写
            </Button>
            <Button loading={retrieveLoading} onClick={handleRetrieve}>
              多路检索
            </Button>
          </Space>
        </Space>
      </Card>

      {rewrite ? (
        <Card className="enterprise-card" title="改写结果">
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Space wrap>
              {rewrite.changed ? (
                <Tag color="orange">changed</Tag>
              ) : (
                <Tag color="green">unchanged</Tag>
              )}
              <Typography.Text type="secondary">原因：{rewrite.reason || '—'}</Typography.Text>
            </Space>
            <Table
              rowKey={(r, i) => `${r.path}-${i}`}
              size="small"
              columns={rewriteColumns}
              dataSource={rewrite.variants ?? []}
              pagination={false}
              locale={{ emptyText: '无改写结果' }}
            />
          </Space>
        </Card>
      ) : (
        <Card className="enterprise-card">
          <Empty description="输入问题后点击「改写」" />
        </Card>
      )}

      {retrieve ? (
        retrieve.degraded ? (
          <Alert
            type="warning"
            showIcon
            message="多路检索降级"
            description={retrieve.reason || '后端暂不可用，已降级'}
          />
        ) : (
          <Card className="enterprise-card" title="多路检索">
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <Divider orientation="left" plain>
                融合排序（ranked）
              </Divider>
              <Table
                rowKey={(r, i) => `${r.file_name}-${i}`}
                size="small"
                columns={rankedColumns}
                dataSource={retrieve.ranked ?? []}
                pagination={false}
                locale={{ emptyText: '无检索结果' }}
              />
              {retrieve.per_path && Object.keys(retrieve.per_path).length ? (
                <>
                  <Divider orientation="left" plain>
                    每路结果（per_path）
                  </Divider>
                  <Table
                    rowKey={(r) => r.path}
                    size="small"
                    pagination={false}
                    columns={[
                      { title: '路径', dataIndex: 'path', width: 160 },
                      {
                        title: '结果',
                        dataIndex: 'result',
                        render: (v: unknown) => (
                          <Typography.Text code style={{ whiteSpace: 'pre-wrap' }}>
                            {typeof v === 'string' ? v : JSON.stringify(v)}
                          </Typography.Text>
                        ),
                      },
                    ]}
                    dataSource={Object.entries(retrieve.per_path).map(([path, result]) => ({
                      path,
                      result,
                    }))}
                  />
                </>
              ) : null}
            </Space>
          </Card>
        )
      ) : null}
    </Space>
  );

  const taxonomyTab = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="意图体系 V2"
        description="7 类互斥意图 + 兜底 + 优先级；按优先级从上到下匹配，命中即返回，未命中走兜底。"
      />

      <Card
        className="enterprise-card"
        title="分类表"
        extra={
          <Button type="primary" loading={taxonomyLoading} onClick={handleLoadTaxonomy}>
            加载分类表
          </Button>
        }
      >
        {taxonomy ? (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Table
              rowKey={(r, i) => `${r.key}-${i}`}
              size="small"
              columns={taxonomyColumns}
              dataSource={taxonomy.specs ?? []}
              pagination={false}
              scroll={{ x: 'max-content' }}
              locale={{ emptyText: '无分类项' }}
            />
            <Alert
              type={taxonomy.validation?.ok ? 'success' : 'warning'}
              showIcon
              message={
                taxonomy.validation?.ok
                  ? '校验通过'
                  : `校验未通过（${taxonomy.validation?.issues?.length ?? 0} 项）`
              }
              description={
                taxonomy.validation?.issues?.length ? (
                  <ul style={{ margin: 0, paddingLeft: 20 }}>
                    {taxonomy.validation.issues.map((it, i) => (
                      <li key={i}>{it}</li>
                    ))}
                  </ul>
                ) : undefined
              }
            />
          </Space>
        ) : (
          <Empty description="点击「加载分类表」查看意图分类" />
        )}
      </Card>

      <Card className="enterprise-card" title="意图判定">
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <TextArea
            rows={2}
            value={v2Question}
            onChange={(e) => setV2Question(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <Button type="primary" loading={v2Loading} onClick={handleIntentV2}>
            判定
          </Button>
        </Space>

        {v2 ? (
          <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
            <Space wrap>
              <Tag color="blue">{v2.key || '—'}</Tag>
              <Typography.Text>{v2.name || '—'}</Typography.Text>
              <Tag color="cyan">
                置信度 {v2.confidence == null ? '—' : Number(v2.confidence).toFixed(3)}
              </Tag>
              <Typography.Text type="secondary">来源：{v2.source || '—'}</Typography.Text>
            </Space>
            {v2.signals?.length ? (
              <div>
                <Typography.Text type="secondary">signals：</Typography.Text>{' '}
                <Space size={[4, 4]} wrap>
                  {v2.signals.map((s, i) => (
                    <Tag key={i}>{s}</Tag>
                  ))}
                </Space>
              </div>
            ) : null}
            {v2.matched_rules?.length ? (
              <div>
                <Typography.Text type="secondary">matched_rules：</Typography.Text>{' '}
                <Space size={[4, 4]} wrap>
                  {v2.matched_rules.map((s, i) => (
                    <Tag key={i} color="purple">
                      {s}
                    </Tag>
                  ))}
                </Space>
              </div>
            ) : null}
            {v2.explain ? (
              <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', marginBottom: 0 }}>
                <Typography.Text type="secondary">explain：</Typography.Text>
                {v2.explain}
              </Typography.Paragraph>
            ) : null}
          </Space>
        ) : null}
      </Card>
    </Space>
  );

  const items = useMemo(
    () => [
      { key: 'intent', label: '意图识别', children: intentTab },
      { key: 'terms', label: '术语识别', children: termsTab },
      { key: 'verify', label: '防幻觉校验', children: verifyTab },
      { key: 'corpus', label: '语料审核', children: corpusTab },
      { key: 'compress', label: '上下文压缩', children: compressTab },
      { key: 'rewrite', label: '查询改写', children: rewriteTab },
      { key: 'taxonomy', label: '意图体系', children: taxonomyTab },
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
      compressInput,
      compressTool,
      compressKind,
      compressLoading,
      compress,
      ctxRetrieval,
      ctxTool,
      ctxHistory,
      ctxBudget,
      ctxLoading,
      ctxResult,
      rewriteQuestion,
      rewriteLoading,
      rewrite,
      retrieveLoading,
      retrieve,
      taxonomyLoading,
      taxonomy,
      v2Question,
      v2Loading,
      v2,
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
