import type { ReactNode } from 'react';
import { Button, Input, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { McpCallLog } from '../../../api/types';
import { LOG_PAGE_SIZE, successTone } from './mcpMeta';
import type { McpController } from './useMcpController';
import MobilePager from './MobilePager';
import styles from './mcpSections.module.css';

interface McpLogsSectionProps {
  controller: McpController;
}

/** 调用日志区块：按服务名过滤 + 服务端分页 */
export default function McpLogsSection({ controller }: McpLogsSectionProps) {
  const columns: ColumnsType<McpCallLog> = [
    { title: '服务', dataIndex: 'serverName', key: 'serverName', width: 150 },
    { title: '工具', dataIndex: 'toolName', key: 'toolName', width: 150 },
    {
      title: '成功',
      dataIndex: 'success',
      key: 'success',
      width: 90,
      render: (value?: number) => (
        <StatusTag tone={successTone(value)}>{Number(value) === 1 ? '成功' : '失败'}</StatusTag>
      ),
    },
    {
      title: '耗时(ms)',
      dataIndex: 'latencyMs',
      key: 'latencyMs',
      width: 100,
    },
    {
      title: '错误',
      dataIndex: 'errorMsg',
      key: 'errorMsg',
      ellipsis: true,
      render: (value?: string) => <span className={styles.errorText}>{value || '-'}</span>,
    },
    { title: '调用方', dataIndex: 'caller', key: 'caller', width: 120 },
    { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
  ];

  const renderMobileCard = (row: McpCallLog): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div>
          <div className={styles.cardTitle}>{row.toolName || '-'}</div>
          <div className={styles.cardMeta}>{row.serverName}</div>
        </div>
        <StatusTag tone={successTone(row.success)}>
          {Number(row.success) === 1 ? '成功' : '失败'}
        </StatusTag>
      </div>
      {row.errorMsg ? <div className={styles.errorText}>{row.errorMsg}</div> : null}
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>耗时(ms)</div>
          <div className={styles.fieldValue}>{row.latencyMs ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>调用方</div>
          <div className={styles.fieldValue}>{row.caller || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>时间</div>
          <div className={styles.fieldValue}>{row.createTime || '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <SectionCard title="调用日志" description={`共 ${controller.logTotal} 条调用记录`}>
      <Space className={styles.toolbar} size={8} wrap>
        <Input.Search
          allowClear
          className={styles.logSearch}
          placeholder="按服务名过滤"
          value={controller.logFilterDraft}
          onChange={(event) => controller.setLogFilterDraft(event.target.value)}
          onSearch={controller.searchLogs}
        />
        <Button onClick={controller.reloadLogs}>刷新</Button>
      </Space>
      <DataTable<McpCallLog>
        rowKey="id"
        columns={columns}
        dataSource={controller.logs}
        loading={controller.logLoading}
        pagination={{
          current: controller.logPage,
          pageSize: LOG_PAGE_SIZE,
          total: controller.logTotal,
          showTotal: (count: number) => `共 ${count} 条`,
          onChange: (next: number) => controller.changeLogPage(next),
        }}
        emptyText={<EmptyState title="暂无调用日志" description="服务被调用后此处记录调用明细" />}
        mobileTitle={(row) => row.toolName || '-'}
        renderMobileCard={renderMobileCard}
      />
      <MobilePager
        current={controller.logPage}
        pageSize={LOG_PAGE_SIZE}
        total={controller.logTotal}
        onChange={(next) => controller.changeLogPage(next)}
      />
    </SectionCard>
  );
}
