import { useState } from 'react';
import { Button, Popconfirm, Space, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { InboxOutlined, ReloadOutlined } from '@ant-design/icons';
import { kbAdminApi } from '../../../api';
import { useAsync } from '../../../lib/useAsync';
import { DataTable, SectionCard, StatusTag } from '../../../components/ui';
import { PAGE_SIZE } from './kbMeta';
import ChunkListModal from './ChunkListModal';
import styles from './VectorPanel.module.css';

/** 向量记录：后端字段不固定，按动态列渲染 */
type VectorRow = Record<string, unknown>;

/** 移动端卡片跳过的内部字段 */
const INTERNAL_KEY = '__rowKey';

/** 单元格取值：对象拍平为 JSON，其余转字符串 */
function renderValue(value: unknown): string {
  if (typeof value === 'object' && value !== null) return JSON.stringify(value);
  return String(value ?? '');
}

/**
 * 向量库区块（ADMIN）：向量统计 + 索引运维动作 + 文档片段查看。
 * 只在「向量库」tab 下挂载，切走即卸载，避免后台轮询。
 */
export default function VectorPanel() {
  const [page, setPage] = useState(1);
  const [chunks, setChunks] = useState<VectorRow[]>([]);
  const [chunkOpen, setChunkOpen] = useState(false);
  const [chunkLoading, setChunkLoading] = useState(false);

  const vectorsQuery = useAsync(() => kbAdminApi.vectors({ page, size: PAGE_SIZE }), [page]);
  const ingestQuery = useAsync(() => kbAdminApi.ingestStatus(), []);

  const rows = vectorsQuery.data?.records ?? [];
  const total = vectorsQuery.data?.total ?? 0;
  const running = Boolean(ingestQuery.data?.running);

  /** 列由首条记录的字段动态生成，与旧版一致 */
  const columns: ColumnsType<VectorRow> =
    rows.length > 0
      ? Object.keys(rows[0]).map((key) => ({
          title: key,
          dataIndex: key,
          key,
          ellipsis: true,
          render: (value: unknown) => renderValue(value),
        }))
      : [];

  /** 向量记录没有稳定主键，用行号兜底（与旧版一致） */
  const tableRows = rows.map((row, index) => ({ ...row, [INTERNAL_KEY]: String(index) }));

  /** 触发类动作：成功提示 + 失败交给拦截器 */
  const runAction = async (action: () => Promise<unknown>, okText: string) => {
    try {
      await action();
      message.success(okText);
    } catch {
      // 拦截器已提示
    }
  };

  /** 清空向量后回到第 1 页（与旧版 loadVectors(1) 一致） */
  const reloadFromFirstPage = () => {
    if (page === 1) {
      vectorsQuery.reload();
      return;
    }
    setPage(1);
  };

  const openChunks = async (row: VectorRow) => {
    const name = String(row.document ?? row.fileName ?? row.name ?? '');
    if (!name) {
      message.warning('该向量缺少文档名，无法查看片段');
      return;
    }
    setChunks([]);
    setChunkOpen(true);
    setChunkLoading(true);
    try {
      setChunks(await kbAdminApi.chunks(name));
    } catch {
      // 拦截器已提示
    } finally {
      setChunkLoading(false);
    }
  };

  const actions = (
    <div className={styles.actions}>
      <Popconfirm title="确认重建索引？" onConfirm={() => runAction(kbAdminApi.rebuild, '已触发重建索引')}>
        <Button size="small">重建索引</Button>
      </Popconfirm>
      <Popconfirm title="确认触发入库？" onConfirm={() => runAction(kbAdminApi.ingest, '已触发入库')}>
        <Button size="small">入库</Button>
      </Popconfirm>
      <Popconfirm title="确认同步文件？" onConfirm={() => runAction(kbAdminApi.syncFiles, '已触发同步')}>
        <Button size="small">同步文件</Button>
      </Popconfirm>
      <Popconfirm
        title="确认清空全部向量？"
        onConfirm={async () => {
          await runAction(kbAdminApi.clearVectors, '已清空向量');
          reloadFromFirstPage();
        }}
      >
        <Button size="small" danger>
          清空向量
        </Button>
      </Popconfirm>
      <Button
        size="small"
        icon={<ReloadOutlined />}
        aria-label="刷新向量列表"
        onClick={() => vectorsQuery.reload()}
      />
    </div>
  );

  return (
    <>
      <SectionCard
        title={
          <Space size={8}>
            <InboxOutlined />
            向量库
            <StatusTag tone={running ? 'info' : 'neutral'}>{running ? '入库中' : '空闲'}</StatusTag>
          </Space>
        }
        description={`共 ${total} 条向量`}
      >
        {actions}
        <DataTable<VectorRow>
          columns={columns}
          dataSource={tableRows}
          rowKey={INTERNAL_KEY}
          loading={vectorsQuery.loading}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showTotal: (count: number) => `共 ${count} 条向量`,
            onChange: (next: number) => setPage(next),
          }}
          emptyText="暂无向量"
          renderMobileCard={(row) => (
            <dl className={styles.vectorCard}>
              {Object.entries(row)
                .filter(([key]) => key !== INTERNAL_KEY)
                .map(([key, value]) => (
                  <div className={styles.vectorField} key={key}>
                    <dt>{key}</dt>
                    <dd>{renderValue(value)}</dd>
                  </div>
                ))}
            </dl>
          )}
          mobileActions={(row) => (
            <Button size="small" onClick={() => openChunks(row)}>
              查看文档片段
            </Button>
          )}
        />
      </SectionCard>

      <ChunkListModal
        open={chunkOpen}
        chunks={chunks}
        loading={chunkLoading}
        onClose={() => setChunkOpen(false)}
      />
    </>
  );
}
