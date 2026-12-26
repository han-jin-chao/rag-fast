import { useState } from 'react';
import { Button, Form, Input, Modal, Pagination, Popconfirm, Spin, message } from 'antd';
import { CheckOutlined, CloseOutlined } from '@ant-design/icons';
import { auditApi } from '../../api';
import type { FileItem } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { formatBytes, formatDateTime } from '../../lib/format';
import { EmptyState, PageContainer } from '../../components/ui';
import styles from './Audit.module.css';

/** 审核管理移动端（仅 ADMIN）：卡片列表 + 通过 / 驳回（按钮 ≥44px） */
export default function AuditMobile() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [rejectTarget, setRejectTarget] = useState<FileItem | null>(null);
  const [rejectForm] = Form.useForm<{ remark: string }>();

  const { data, loading, run } = useAsync(
    () => auditApi.pending({ page, size }),
    [page, size],
  );
  const records = data?.records ?? [];
  const total = data?.total ?? 0;

  const handleApprove = async (record: FileItem) => {
    await auditApi.audit(record.id, { approved: true });
    message.success(`已通过「${record.fileName}」`);
    void run();
  };

  const handleReject = async () => {
    if (!rejectTarget) return;
    const values = await rejectForm.validateFields();
    await auditApi.audit(rejectTarget.id, { approved: false, remark: values.remark });
    message.success(`已驳回「${rejectTarget.fileName}」`);
    setRejectTarget(null);
    rejectForm.resetFields();
    void run();
  };

  return (
    <PageContainer title="审核管理" description={`共 ${total} 条待审核文件`}>
      <div className={styles.page}>
        {loading ? (
          <div className={styles.loadingWrap}>
            <Spin />
          </div>
        ) : records.length === 0 ? (
          <EmptyState title="暂无待审核文件" description="用户上传的新文件会出现在这里。" />
        ) : (
          <div className={styles.cardList}>
            {records.map((record) => (
              <div className={styles.card} key={record.id}>
                <div className={styles.fileName}>{record.fileName}</div>
                <div className={styles.fileMeta}>
                  <span>{formatBytes(record.fileSize)}</span>
                  <span>{formatDateTime(record.createTime)}</span>
                </div>
                <div className={styles.actions}>
                  <Popconfirm title="确认通过该文件审核？" onConfirm={() => handleApprove(record)}>
                    <Button
                      type="primary"
                      block
                      className={styles.touchBtn}
                      icon={<CheckOutlined />}
                    >
                      通过
                    </Button>
                  </Popconfirm>
                  <Button
                    danger
                    block
                    className={styles.touchBtn}
                    icon={<CloseOutlined />}
                    onClick={() => setRejectTarget(record)}
                  >
                    驳回
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {total > size && (
          <div className={styles.pager}>
            <Pagination
              current={page}
              pageSize={size}
              total={total}
              showSizeChanger
              showTotal={(t) => `共 ${t} 条`}
              onChange={(p, s) => {
                setPage(p);
                setSize(s);
              }}
            />
          </div>
        )}

        <Modal
          title={`驳回文件：${rejectTarget?.fileName ?? ''}`}
          open={!!rejectTarget}
          onOk={handleReject}
          onCancel={() => {
            setRejectTarget(null);
            rejectForm.resetFields();
          }}
          okText="确认驳回"
          okButtonProps={{ danger: true }}
          destroyOnHidden
        >
          <Form form={rejectForm} layout="vertical">
            <Form.Item
              name="remark"
              label="驳回原因"
              rules={[{ required: true, message: '请填写驳回原因' }]}
            >
              <Input.TextArea rows={3} placeholder="请填写驳回原因，将展示给上传者" />
            </Form.Item>
          </Form>
        </Modal>
      </div>
    </PageContainer>
  );
}
