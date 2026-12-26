import { useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Descriptions, Modal, Popconfirm, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, EyeOutlined, ReloadOutlined } from '@ant-design/icons';
import { evalApi } from '../../../api';
import type { EvalResultItem, EvalRun } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal, formatDuration, formatPercent } from '../../../lib/format';
import { statusMeta } from '../evalShared';
import styles from './EvalRunsSection.module.css';

interface Props {
  runs: EvalRun[];
  runsTotal: number;
  runsLoading: boolean;
  runPage: number;
  runSize: number;
  onPageChange: (page: number, size: number) => void;
  onRefresh: () => void;
  onDeleteRun: (id: number) => Promise<void>;
}

/** 明细表列定义 */
const resultColumns: ColumnsType<EvalResultItem> = [
  { title: '问题', dataIndex: 'question', ellipsis: true, width: 240 },
  { title: '分组', dataIndex: 'groupName', width: 100 },
  {
    title: '通过',
    dataIndex: 'passed',
    width: 80,
    render: (v: boolean) =>
      v ? <StatusTag tone="success">通过</StatusTag> : <StatusTag tone="error">未通过</StatusTag>,
  },
  {
    title: '召回@K',
    dataIndex: 'recallAtK',
    width: 90,
    render: (v: number | null) => formatDecimal(v, 3),
  },
  {
    title: '幻觉率',
    dataIndex: 'hallucinationRate',
    width: 90,
    render: (v: number | null) => formatDecimal(v, 3),
  },
  {
    title: '耗时',
    dataIndex: 'latencyMs',
    width: 90,
    render: (v: number | null) => formatDuration(v),
  },
  { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
  { title: '错误', dataIndex: 'errorMsg', ellipsis: true },
];

/** 评测批次列表 + 批次详情弹窗 */
export default function EvalRunsSection({
  runs,
  runsTotal,
  runsLoading,
  runPage,
  runSize,
  onPageChange,
  onRefresh,
  onDeleteRun,
}: Props) {
  const [detail, setDetail] = useState<EvalRun | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const showDetail = async (id: number) => {
    setDetailLoading(true);
    try {
      setDetail(await evalApi.runDetail(id));
    } catch {
      // 拦截器已提示
    } finally {
      setDetailLoading(false);
    }
  };

  const columns: ColumnsType<EvalRun> = [
    { title: '批次名称', dataIndex: 'name', ellipsis: true },
    {
      title: '评测方案',
      dataIndex: 'planName',
      width: 150,
      render: (v: string) =>
        v ? <StatusTag tone="info">{v}</StatusTag> : <span className={styles.muted}>临时执行</span>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (s: string) => {
        const meta = statusMeta(s);
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    { title: '模式', dataIndex: 'mode', width: 90, render: (m: string) => <StatusTag tone="neutral">{m}</StatusTag> },
    { title: 'K', dataIndex: 'k', width: 60 },
    { title: '用例数', dataIndex: 'caseCount', width: 90 },
    {
      title: '通过率',
      dataIndex: 'passRate',
      width: 100,
      render: (v: number | null) => formatPercent(v, 0),
    },
    { title: '创建时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 150,
      render: (_, r) => (
        <Space>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => void showDetail(r.id)}>
            查看
          </Button>
          <Popconfirm title="确定删除该评测批次？" onConfirm={() => void onDeleteRun(r.id)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  /** 移动端批次卡片 */
  const renderRunCard = (r: EvalRun): ReactNode => {
    const meta = statusMeta(r.status);
    return (
      <>
        <div className={styles.cardHead}>
          <div className={styles.cardTitle}>{r.name}</div>
          <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
        </div>
        <div className={styles.cardMeta}>
          {r.planName || '临时执行'} · {r.mode} · Top-K {r.k}
        </div>
        <div className={styles.cardGrid}>
          <div>
            <div className={styles.fieldLabel}>用例数</div>
            <div className={styles.fieldValue}>{r.caseCount}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>通过率</div>
            <div className={styles.fieldValue}>{formatPercent(r.passRate, 0)}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>创建时间</div>
            <div className={styles.fieldValue}>{r.createTime}</div>
          </div>
        </div>
      </>
    );
  };

  return (
    <SectionCard
      title={`评测批次（${runsTotal}）`}
      description="每次执行生成一个批次，可查看明细、删除"
      extra={
        <Button icon={<ReloadOutlined />} onClick={onRefresh}>
          刷新
        </Button>
      }
    >
      <DataTable<EvalRun>
        rowKey="id"
        size="small"
        loading={runsLoading}
        columns={columns}
        dataSource={runs}
        pagination={{
          current: runPage,
          pageSize: runSize,
          total: runsTotal,
          showSizeChanger: true,
          showTotal: (t) => `共 ${t} 个批次`,
          onChange: onPageChange,
        }}
        emptyText={<EmptyState title="暂无评测批次" description="请在上方创建评测方案" />}
        mobileTitle={(r) => r.name}
        renderMobileCard={renderRunCard}
        mobileActions={(r) => (
          <Space>
            <Button size="small" onClick={() => void showDetail(r.id)}>
              查看
            </Button>
            <Popconfirm title="确定删除该评测批次？" onConfirm={() => void onDeleteRun(r.id)}>
              <Button size="small" danger>
                删除
              </Button>
            </Popconfirm>
          </Space>
        )}
      />

      <Modal
        open={!!detail}
        title={detail ? `评测批次：${detail.name}` : '评测批次详情'}
        width={1000}
        footer={null}
        onCancel={() => setDetail(null)}
        destroyOnHidden
      >
        {detail && (
          <Space direction="vertical" size={16} className={styles.fullWidth}>
            <Descriptions bordered size="small" column={4}>
              <Descriptions.Item label="状态">
                <StatusTag tone={statusMeta(detail.status).tone}>
                  {statusMeta(detail.status).label}
                </StatusTag>
              </Descriptions.Item>
              <Descriptions.Item label="模式">{detail.mode}</Descriptions.Item>
              <Descriptions.Item label="K">{detail.k}</Descriptions.Item>
              <Descriptions.Item label="用例数">{detail.caseCount}</Descriptions.Item>
              <Descriptions.Item label="通过率">{formatPercent(detail.passRate, 0)}</Descriptions.Item>
              <Descriptions.Item label="平均召回">{formatDecimal(detail.avgRecall, 3)}</Descriptions.Item>
              <Descriptions.Item label="平均精确率">
                {formatDecimal(detail.avgPrecision, 3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均 MRR">{formatDecimal(detail.avgMrr, 3)}</Descriptions.Item>
              <Descriptions.Item label="平均 BLEU">{formatDecimal(detail.avgBleu, 3)}</Descriptions.Item>
              <Descriptions.Item label="平均 ROUGE-L">
                {formatDecimal(detail.avgRouge, 3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均引用准确率">
                {formatDecimal(detail.avgCitation, 3)}
              </Descriptions.Item>
              <Descriptions.Item label="平均幻觉率">
                {formatDecimal(detail.avgHallucination, 3)}
              </Descriptions.Item>
              <Descriptions.Item label="错误信息" span={4}>
                {detail.errorMsg || '—'}
              </Descriptions.Item>
            </Descriptions>

            <DataTable<EvalResultItem>
              rowKey="id"
              size="small"
              loading={detailLoading}
              dataSource={detail.results || []}
              pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
              columns={resultColumns}
              emptyText={<EmptyState title="暂无明细" />}
            />
          </Space>
        )}
      </Modal>
    </SectionCard>
  );
}
