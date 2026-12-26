import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DownloadOutlined } from '@ant-design/icons';
import { dwApi } from '../../../api';
import type { DwExport } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import MobilePager from './MobilePager';
import styles from './sections.module.css';

/** 每页条数：与后端默认分页一致 */
const PAGE_SIZE = 10;

/** 导出记录：导出当前报表并查看历史导出任务 */
export default function ExportSection() {
  const [exports, setExports] = useState<DwExport[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);

  const load = async (nextPage = 1) => {
    setLoading(true);
    try {
      const data = await dwApi.exports({ page: nextPage, size: PAGE_SIZE });
      setExports(data.records);
      setTotal(data.total);
      setPage(nextPage);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(1);
  }, []);

  /** 「导出当前报表」= 报表列表中的第一条报表（与旧版取 reports[0] 的口径一致） */
  const doExport = async () => {
    setExporting(true);
    try {
      const reportPage = await dwApi.reports({ page: 1, size: 1 });
      const target = reportPage.records[0];
      if (!target) {
        message.warning('请先创建报表');
        return;
      }
      await dwApi.createExport({ reportId: target.id, name: target.name });
      message.success('导出任务已完成');
      await load(1);
    } catch {
      // 拦截器已提示
    } finally {
      setExporting(false);
    }
  };

  const columns: ColumnsType<DwExport> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    { title: '行数', dataIndex: 'rowCount', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 120,
      render: (value: string | undefined) =>
        value === 'SUCCESS' ? (
          <StatusTag tone="success">{value}</StatusTag>
        ) : (
          <StatusTag tone="warning">{value ?? '-'}</StatusTag>
        ),
    },
    { title: '创建时间', dataIndex: 'createTime', width: 190 },
  ];

  const renderMobileCard = (record: DwExport): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.fileName || `导出任务 #${record.id}`}</div>
        {record.status === 'SUCCESS' ? (
          <StatusTag tone="success">{record.status}</StatusTag>
        ) : (
          <StatusTag tone="warning">{record.status ?? '-'}</StatusTag>
        )}
      </div>
      <div className={styles.cardMeta}>创建时间：{record.createTime || '-'}</div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>行数</div>
          <div className={styles.fieldValue}>{record.rowCount ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>报表ID</div>
          <div className={styles.fieldValue}>{record.reportId ?? '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <SectionCard
      title="导出记录"
      description="把报表导出为文件，并查看历史导出任务的状态"
      extra={
        <Button type="primary" icon={<DownloadOutlined />} loading={exporting} onClick={() => void doExport()}>
          导出当前报表
        </Button>
      }
    >
      <DataTable<DwExport>
        rowKey="id"
        columns={columns}
        dataSource={exports}
        loading={loading}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total,
          showTotal: (t) => `共 ${t} 条`,
          onChange: (next) => void load(next),
        }}
        emptyText={<EmptyState title="暂无导出记录" description="先在「报表与可视化」创建报表，再回来导出" />}
        mobileTitle={(record) => record.fileName || `导出任务 #${record.id}`}
        renderMobileCard={renderMobileCard}
      />
      <MobilePager
        current={page}
        pageSize={PAGE_SIZE}
        total={total}
        onChange={(next) => void load(next)}
      />
    </SectionCard>
  );
}
