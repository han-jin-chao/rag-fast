import { useState } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Space, message } from 'antd';
import { CheckOutlined, CloseOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { auditApi } from '../../api';
import type { FileItem } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { formatBytes, formatDateTime } from '../../lib/format';
import { DataTable, PageContainer, SectionCard } from '../../components/ui';
import styles from './Audit.module.css';

/** 审核管理页（仅 ADMIN）：待审核文件列表，通过 / 驳回 */
export default function AuditPage() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  // 驳回弹窗状态
  const [rejectTarget, setRejectTarget] = useState<FileItem | null>(null);
  const [rejectForm] = Form.useForm<{ remark: string }>();

  const { data, loading, run } = useAsync(
    () => auditApi.pending({ page, size }),
    [page, size],
  );
  const records = data?.records ?? [];
  const total = data?.total ?? 0;

  // 审核通过
  const handleApprove = async (record: FileItem) => {
    await auditApi.audit(record.id, { approved: true });
    message.success(`已通过「${record.fileName}」`);
    void run();
  };

  // 提交驳回（需填写原因）
  const handleReject = async () => {
    if (!rejectTarget) return;
    const values = await rejectForm.validateFields();
    await auditApi.audit(rejectTarget.id, {
      approved: false,
      remark: values.remark,
    });
    message.success(`已驳回「${rejectTarget.fileName}」`);
    setRejectTarget(null);
    rejectForm.resetFields();
    void run();
  };

  const columns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    {
      title: '大小',
      dataIndex: 'fileSize',
      width: 110,
      render: (value: number) => formatBytes(value),
    },
    {
      title: '上传时间',
      dataIndex: 'createTime',
      width: 180,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: '操作',
      width: 180,
      render: (_, record) => (
        <Space>
          <Popconfirm title="确认通过该文件审核？" onConfirm={() => handleApprove(record)}>
            <Button type="primary" size="small" icon={<CheckOutlined />}>
              通过
            </Button>
          </Popconfirm>
          <Button
            danger
            size="small"
            icon={<CloseOutlined />}
            onClick={() => setRejectTarget(record)}
          >
            驳回
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <PageContainer
      title="审核管理"
      description="审核用户上传的文件：通过后进入知识库，驳回需填写原因并反馈给上传者。"
    >
      <div className={styles.page}>
        <SectionCard title="待审核文件" description={`共 ${total} 条待处理`} flush>
          <DataTable<FileItem>
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={records}
            pagination={{
              current: page,
              pageSize: size,
              total,
              showSizeChanger: true,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p, s) => {
                setPage(p);
                setSize(s);
              },
            }}
          />
        </SectionCard>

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
