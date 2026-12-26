import { useState } from 'react';
import { Alert, Button, Input, Space, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { classifyIntentV2, getIntentTaxonomy } from '../../../api/guardViz';
import type { IntentSpec, IntentTaxonomyResult, IntentV2Result } from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import { errMsg } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

/** 意图分类表列 */
const taxonomyColumns: ColumnsType<IntentSpec> = [
  {
    title: '类别',
    dataIndex: 'key',
    width: 130,
    render: (v: string) => (v ? <StatusTag tone="info">{v}</StatusTag> : '—'),
  },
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
    render: (v: boolean) => (v ? <StatusTag tone="success">是</StatusTag> : <StatusTag tone="neutral">否</StatusTag>),
  },
  { title: '优先级', dataIndex: 'priority', width: 80, render: (v: number) => v ?? '—' },
];

/** 意图体系 V2：7 类互斥意图 + 兜底 + 优先级，按优先级从上到下匹配 */
export default function RagGuardTaxonomySection() {
  const [taxonomyLoading, setTaxonomyLoading] = useState(false);
  const [taxonomy, setTaxonomy] = useState<IntentTaxonomyResult | null>(null);
  const [question, setQuestion] = useState('');
  const [v2Loading, setV2Loading] = useState(false);
  const [v2, setV2] = useState<IntentV2Result | null>(null);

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
    if (!question.trim()) {
      message.warning('请输入问题');
      return;
    }
    setV2Loading(true);
    try {
      setV2(await classifyIntentV2(question.trim()));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setV2Loading(false);
    }
  };

  return (
    <div className={styles.stack}>
      <Alert
        type="info"
        showIcon
        message="意图体系 V2"
        description="7 类互斥意图 + 兜底 + 优先级；按优先级从上到下匹配，命中即返回，未命中走兜底。"
      />

      <SectionCard
        title="分类表"
        description="意图分类定义、触发词与是否检索，附一致性校验"
        extra={
          <Button type="primary" loading={taxonomyLoading} onClick={() => void handleLoadTaxonomy()}>
            加载分类表
          </Button>
        }
      >
        {taxonomy ? (
          <div className={styles.stack}>
            <DataTable<IntentSpec>
              rowKey={(r) => `${r.key ?? ''}`}
              size="small"
              columns={taxonomyColumns}
              dataSource={taxonomy.specs ?? []}
              pagination={false}
              emptyText="无分类项"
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
                  <ul className={styles.noteList}>
                    {taxonomy.validation.issues.map((it, i) => (
                      <li key={i}>{it}</li>
                    ))}
                  </ul>
                ) : undefined
              }
            />
          </div>
        ) : (
          <EmptyState title="点击「加载分类表」查看意图分类" />
        )}
      </SectionCard>

      <SectionCard title="意图判定" description="输入问题，按分类表判定意图并给出命中规则与解释">
        <div className={styles.form}>
          <TextArea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <div className={styles.formActions}>
            <Button type="primary" loading={v2Loading} onClick={() => void handleIntentV2()}>
              判定
            </Button>
          </div>
        </div>

        {v2 ? (
          <div className={styles.stack}>
            <Space wrap>
              <StatusTag tone="info">{v2.key || '—'}</StatusTag>
              <span>{v2.name || '—'}</span>
              <Tag color="cyan">
                置信度 {v2.confidence == null ? '—' : formatDecimal(v2.confidence, 3)}
              </Tag>
              <span className={styles.metaLabel}>来源：{v2.source || '—'}</span>
            </Space>
            {v2.signals?.length ? (
              <div>
                <span className={styles.metaLabel}>signals：</span>{' '}
                <Space size={[4, 4]} wrap>
                  {v2.signals.map((s, i) => (
                    <Tag key={i}>{s}</Tag>
                  ))}
                </Space>
              </div>
            ) : null}
            {v2.matched_rules?.length ? (
              <div>
                <span className={styles.metaLabel}>matched_rules：</span>{' '}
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
              <code className={styles.codeBlock}>
                <span className={styles.metaLabel}>explain：</span>
                {v2.explain}
              </code>
            ) : null}
          </div>
        ) : null}
      </SectionCard>
    </div>
  );
}
