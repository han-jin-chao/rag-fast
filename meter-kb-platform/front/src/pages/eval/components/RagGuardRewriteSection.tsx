import { useState } from 'react';
import { Alert, Button, Divider, Input, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { rewriteQuery, rewriteRetrieve } from '../../../api/guardViz';
import type { RewriteResult, RewriteRetrieveResult, RewriteVariant } from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import { errMsg } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

/** 五路改写结果列 */
const rewriteColumns: ColumnsType<RewriteVariant> = [
  { title: '路径', dataIndex: 'path', width: 160, render: (v: string) => v || '—' },
  {
    title: '改写后 query',
    dataIndex: 'query',
    render: (v: string) => <code className={styles.code}>{v || '—'}</code>,
  },
];

/** 融合排序结果列 */
const rankedColumns: ColumnsType<{ file_name?: string; score?: number }> = [
  { title: '文件名', dataIndex: 'file_name', ellipsis: true, render: (v: string) => v || '—' },
  {
    title: '分数',
    dataIndex: 'score',
    width: 120,
    render: (v: number | undefined) => (v == null ? '—' : formatDecimal(v, 4)),
  },
];

interface PerPathRow {
  path: string;
  result: unknown;
}

/** 每路检索结果列 */
const perPathColumns: ColumnsType<PerPathRow> = [
  { title: '路径', dataIndex: 'path', width: 200 },
  {
    title: '结果',
    dataIndex: 'result',
    render: (v: unknown) => (
      <code className={styles.codeBlock}>{typeof v === 'string' ? v : JSON.stringify(v)}</code>
    ),
  },
];

/** 查询改写：五路改写（normalize / expand / decompose / hyde / synonym）+ 多路融合检索 */
export default function RagGuardRewriteSection() {
  const [question, setQuestion] = useState('');
  const [rewriteLoading, setRewriteLoading] = useState(false);
  const [rewrite, setRewrite] = useState<RewriteResult | null>(null);
  const [retrieveLoading, setRetrieveLoading] = useState(false);
  const [retrieve, setRetrieve] = useState<RewriteRetrieveResult | null>(null);

  const handleRewrite = async () => {
    if (!question.trim()) {
      message.warning('请输入问题');
      return;
    }
    setRewriteLoading(true);
    setRetrieve(null);
    try {
      setRewrite(await rewriteQuery({ question: question.trim() }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRewriteLoading(false);
    }
  };

  const handleRetrieve = async () => {
    if (!question.trim()) {
      message.warning('请输入问题');
      return;
    }
    setRetrieveLoading(true);
    try {
      setRetrieve(await rewriteRetrieve({ question: question.trim() }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRetrieveLoading(false);
    }
  };

  return (
    <div className={styles.stack}>
      <Alert
        type="info"
        showIcon
        message="五路改写 + 精确查询保护"
        description="五路改写：normalize / expand / decompose / hyde / synonym。精确查询保护：型号、Err 码、规约号、hex、引号串不改写。"
      />

      <SectionCard title="查询改写" description="输入用户问题，生成多路改写并可选做融合检索">
        <div className={styles.form}>
          <TextArea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="输入用户问题，例如：Err-02 故障怎么处理？"
          />
          <Space className={styles.formActions} wrap>
            <Button type="primary" loading={rewriteLoading} onClick={() => void handleRewrite()}>
              改写
            </Button>
            <Button loading={retrieveLoading} onClick={() => void handleRetrieve()}>
              多路检索
            </Button>
          </Space>
        </div>
      </SectionCard>

      {rewrite ? (
        <SectionCard title="改写结果">
          <div className={styles.stack}>
            <Space wrap>
              {rewrite.changed ? <StatusTag tone="warning">changed</StatusTag> : <StatusTag tone="success">unchanged</StatusTag>}
              <span className={styles.metaLabel}>原因：{rewrite.reason || '—'}</span>
            </Space>
            <DataTable<RewriteVariant>
              rowKey={(r) => `${r.path ?? ''}-${r.query ?? ''}`}
              size="small"
              columns={rewriteColumns}
              dataSource={rewrite.variants ?? []}
              pagination={false}
              emptyText="无改写结果"
            />
          </div>
        </SectionCard>
      ) : (
        <SectionCard>
          <EmptyState title="输入问题后点击「改写」" />
        </SectionCard>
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
          <SectionCard title="多路检索">
            <div className={styles.stack}>
              <Divider orientation="left" plain>
                融合排序（ranked）
              </Divider>
              <DataTable<{ file_name?: string; score?: number }>
                rowKey={(r) => `${r.file_name ?? ''}-${r.score ?? ''}`}
                size="small"
                columns={rankedColumns}
                dataSource={retrieve.ranked ?? []}
                pagination={false}
                emptyText="无检索结果"
              />
              {retrieve.per_path && Object.keys(retrieve.per_path).length ? (
                <>
                  <Divider orientation="left" plain>
                    每路结果（per_path）
                  </Divider>
                  <DataTable<PerPathRow>
                    rowKey="path"
                    size="small"
                    columns={perPathColumns}
                    dataSource={Object.entries(retrieve.per_path).map(([path, result]) => ({
                      path,
                      result,
                    }))}
                    pagination={false}
                  />
                </>
              ) : null}
            </div>
          </SectionCard>
        )
      ) : null}
    </div>
  );
}
