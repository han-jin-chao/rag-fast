import { useState } from 'react';
import { Alert, Button, Collapse, Input, Select, Space, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { compressContext, compressText } from '../../../api/guardViz';
import type { CompressContextResult, CompressResult } from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatCard } from '../../../components/ui';
import { formatDecimal, formatNumber } from '../../../lib/format';
import { errMsg } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

interface PartRow {
  part: string;
  len: number;
  content: string;
}

const partColumns: ColumnsType<PartRow> = [
  { title: '部分', dataIndex: 'part', width: 160 },
  { title: '压缩后长度', dataIndex: 'len', width: 120 },
  {
    title: '内容',
    dataIndex: 'content',
    render: (v: string) => <code className={styles.codeBlock}>{v || '—'}</code>,
  },
];

const KIND_OPTIONS = [
  { value: 'text', label: 'text' },
  { value: 'html', label: 'html' },
  { value: 'md', label: 'md' },
];

/** 上下文压缩：六级分层压缩（单段）+ 整体装配（retrieval / tool / history） */
export default function RagGuardCompressSection() {
  const [input, setInput] = useState('');
  const [tool, setTool] = useState('');
  const [kind, setKind] = useState('text');
  const [loading, setLoading] = useState(false);
  const [compress, setCompress] = useState<CompressResult | null>(null);

  const [ctxRetrieval, setCtxRetrieval] = useState('');
  const [ctxTool, setCtxTool] = useState('');
  const [ctxHistory, setCtxHistory] = useState('');
  const [ctxBudget, setCtxBudget] = useState('24000');
  const [ctxLoading, setCtxLoading] = useState(false);
  const [ctxResult, setCtxResult] = useState<CompressContextResult | null>(null);

  const handleCompress = async () => {
    if (!input.trim()) {
      message.warning('请输入待压缩内容');
      return;
    }
    setLoading(true);
    try {
      setCompress(await compressText({ text: input, tool: tool.trim() || undefined, kind }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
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

  return (
    <div className={styles.stack}>
      <Alert
        type="info"
        showIcon
        message="六级分层压缩"
        description="L0 原样 → L1 清洗 → L2 结构化 → L3 摘要 → L4 缓存 → L5 子 Agent。关键阈值：软限 4000 / 硬限 12000 / 总预算 24000 / 单工具 6000 / 摘要 1200 / 子 Agent 40000 / 返回 800。"
      />

      <SectionCard title="单段压缩" description="对单段工具返回 / 检索片段 / 历史对话做分层压缩">
        <div className={styles.form}>
          <TextArea
            rows={4}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="输入待压缩内容（工具返回 / 检索片段 / 历史对话等）"
          />
          <Space className={styles.formActions} wrap>
            <Input
              className={styles.inlineInput}
              value={tool}
              onChange={(e) => setTool(e.target.value)}
              placeholder="tool 名称（可选）"
            />
            <Select className={styles.inlineSelect} value={kind} onChange={setKind} options={KIND_OPTIONS} />
            <Button type="primary" loading={loading} onClick={() => void handleCompress()}>
              压缩
            </Button>
          </Space>
        </div>
      </SectionCard>

      {compress ? (
        <>
          <div className={styles.kpiGrid}>
            <StatCard label="原始字符" value={formatNumber(compress.original_chars ?? 0)} />
            <StatCard label="压缩后" value={formatNumber(compress.compressed_chars ?? 0)} />
            <StatCard
              label="压缩比"
              value={compress.ratio == null ? '—' : `${formatDecimal(compress.ratio, 2)}×`}
            />
            <StatCard label="命中层级" value={compress.level || '—'} />
          </div>

          <SectionCard title="压缩结果">
            <div className={styles.stack}>
              {compress.cache_id ? (
                <Space>
                  <span className={styles.metaLabel}>cache_id：</span>
                  <Tag color="green">{compress.cache_id}</Tag>
                </Space>
              ) : null}
              <Collapse
                items={[
                  {
                    key: 'text',
                    label: '压缩后文本（点击展开）',
                    children: <code className={styles.codeBlock}>{compress.text || '—'}</code>,
                  },
                ]}
              />
              {compress.notes?.length ? (
                <div>
                  <span className={styles.metaLabel}>notes：</span>
                  <ul className={styles.noteList}>
                    {compress.notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </SectionCard>
        </>
      ) : (
        <SectionCard>
          <EmptyState title="输入内容后点击「压缩」" />
        </SectionCard>
      )}

      <SectionCard title="整体装配" description="把检索结果、工具返回、历史对话按总预算装配压缩">
        <div className={styles.form}>
          <TextArea rows={2} value={ctxRetrieval} onChange={(e) => setCtxRetrieval(e.target.value)} placeholder="retrieval（检索结果）" />
          <TextArea rows={2} value={ctxTool} onChange={(e) => setCtxTool(e.target.value)} placeholder="tool（工具返回）" />
          <TextArea rows={2} value={ctxHistory} onChange={(e) => setCtxHistory(e.target.value)} placeholder="history（历史对话）" />
          <Space className={styles.formActions} wrap>
            <Input
              className={styles.budgetInput}
              value={ctxBudget}
              onChange={(e) => setCtxBudget(e.target.value)}
              placeholder="总预算"
              addonBefore="总预算"
            />
            <Button type="primary" loading={ctxLoading} onClick={() => void handleCompressContext()}>
              装配压缩
            </Button>
          </Space>
        </div>

        {ctxResult ? (
          <div className={styles.stack}>
            <Space wrap>
              <Tag color="blue">预算 {ctxResult.budget ?? '—'}</Tag>
              <Tag color="cyan">合计字符 {ctxResult.total_chars ?? '—'}</Tag>
              {ctxResult.within_budget ? <Tag color="green">within_budget</Tag> : <Tag color="red">超出预算</Tag>}
            </Space>
            {ctxResult.texts ? (
              <DataTable<PartRow>
                rowKey="part"
                size="small"
                columns={partColumns}
                dataSource={Object.entries(ctxResult.texts).map(([part, content]) => ({
                  part,
                  len: (content || '').length,
                  content,
                }))}
                pagination={false}
              />
            ) : null}
          </div>
        ) : null}
      </SectionCard>
    </div>
  );
}
