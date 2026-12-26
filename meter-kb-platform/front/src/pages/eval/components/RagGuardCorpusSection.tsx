import { useState } from 'react';
import { Button, Input, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ScanOutlined } from '@ant-design/icons';
import { getCorpusReview, parseFile } from '../../../api/guardViz';
import type { CorpusReviewItem, CorpusReviewResult } from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatCard, StatusTag } from '../../../components/ui';
import { errMsg, verdictTag } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

/** 语料审核明细列定义 */
const corpusColumns: ColumnsType<CorpusReviewItem> = [
  {
    title: '文件名',
    dataIndex: 'file_name',
    ellipsis: true,
    render: (v: string) => v || '—',
  },
  { title: '评分', dataIndex: 'score', width: 90, render: (v: number | undefined) => v ?? '—' },
  { title: 'verdict', dataIndex: 'verdict', width: 120, render: (v: string) => verdictTag(v) },
  {
    title: '问题列表',
    dataIndex: 'issues',
    render: (issues: CorpusReviewItem['issues']) =>
      issues && issues.length ? (
        <Space size={[4, 4]} wrap>
          {issues.map((it, i) => (
            <StatusTag
              key={i}
              tone={it.level === 'error' ? 'error' : it.level === 'warn' ? 'warning' : 'info'}
            >
              {it.detail || it.type}
            </StatusTag>
          ))}
        </Space>
      ) : (
        '—'
      ),
  },
];

/** 语料审核：扫描知识库目录，逐文件给出质量评分与 pass / warn / reject 结论 */
export default function RagGuardCorpusSection() {
  const [scanning, setScanning] = useState(false);
  const [corpus, setCorpus] = useState<CorpusReviewResult | null>(null);
  const [filePath, setFilePath] = useState('');
  const [parsing, setParsing] = useState(false);
  const [parsed, setParsed] = useState<Record<string, unknown> | null>(null);

  const handleParse = async () => {
    if (!filePath.trim()) {
      message.warning('请输入要解析的文件（相对 data/docs 的路径）');
      return;
    }
    setParsing(true);
    try {
      setParsed(await parseFile({ file: filePath.trim() }));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setParsing(false);
    }
  };

  const handleScan = async () => {
    setScanning(true);
    try {
      setCorpus(await getCorpusReview());
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setScanning(false);
    }
  };

  const summary = corpus?.summary;
  const items = summary?.items ?? [];

  return (
    <div className={styles.stack}>
      <SectionCard
        title="语料审核"
        description="对知识库目录逐文件做质量审核（空文件 / 乱码 / 重复 / 敏感信息 / 标题层级等），按评分给出 pass / warn / reject 结论"
        extra={
          <Button type="primary" icon={<ScanOutlined />} loading={scanning} onClick={() => void handleScan()}>
            扫描知识库
          </Button>
        }
      >
        <EmptyState title="点击「扫描知识库」开始审核" />
      </SectionCard>

      {summary ? (
        <>
          <div className={styles.kpiGrid}>
            <StatCard label="总数" value={summary.total ?? 0} />
            <StatCard label="通过" value={summary.passed ?? 0} footer="verdict = pass" />
            <StatCard label="警告" value={summary.warned ?? 0} footer="verdict = warn" />
            <StatCard label="拒绝" value={summary.rejected ?? 0} footer="verdict = reject" />
          </div>
          <SectionCard title={`逐文件明细（${items.length}）`}>
            <DataTable<CorpusReviewItem>
              rowKey={(r) => `${r.file_name ?? ''}`}
              size="small"
              columns={corpusColumns}
              dataSource={items}
              pagination={items.length > 20 ? { pageSize: 20 } : false}
              emptyText="知识库目录为空"
            />
          </SectionCard>
        </>
      ) : null}

      <SectionCard
        title="结构化解析"
        description="按入库同一套解析器解析单个文件（文本 / 表格 / 图片描述 / 元信息），用于排查「解析后检索不到」"
      >
        <Space.Compact className={styles.formActions}>
          <Input
            value={filePath}
            onChange={(e) => setFilePath(e.target.value)}
            placeholder="例如 电表说明书/DTZ1352.md（相对 data/docs）"
          />
          <Button type="primary" loading={parsing} onClick={() => void handleParse()}>
            解析
          </Button>
        </Space.Compact>
        {parsed ? (
          <pre className={styles.codeBlock}>{JSON.stringify(parsed, null, 2)}</pre>
        ) : (
          <EmptyState title="输入文件路径后点击「解析」" />
        )}
      </SectionCard>
    </div>
  );
}
