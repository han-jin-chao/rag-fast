import { Alert, Button, Input, Modal, Space, Spin, Tag, Typography } from 'antd';
import { DownloadOutlined } from '@ant-design/icons';
import type { DocumentPreview, LocalMessage } from './chatShared';
import styles from '../Chat.module.css';

interface ChatModalsProps {
  // 来源文件预览
  preview: { fileName: string } | null;
  previewContent: DocumentPreview | null;
  previewLoading: boolean;
  downloading: boolean;
  onClosePreview: () => void;
  onDownloadPreview: () => void;
  // 评测轨迹沉淀为用例
  promoteTarget: LocalMessage | null;
  promoteGroup: string;
  promoteAnswer: string;
  promoteSubmitting: boolean;
  onPromoteGroupChange: (value: string) => void;
  onPromoteAnswerChange: (value: string) => void;
  onClosePromote: () => void;
  onPromote: () => void;
}

/** 智能问答的两个弹窗：来源文件全文预览 + 评测轨迹沉淀为用例（桌面 / 移动共用） */
export default function ChatModals({
  preview,
  previewContent,
  previewLoading,
  downloading,
  onClosePreview,
  onDownloadPreview,
  promoteTarget,
  promoteGroup,
  promoteAnswer,
  promoteSubmitting,
  onPromoteGroupChange,
  onPromoteAnswerChange,
  onClosePromote,
  onPromote,
}: ChatModalsProps) {
  return (
    <>
      {/* 来源文件预览 */}
      <Modal
        open={!!preview}
        title={
          <Space size={8}>
            <span>{preview?.fileName || '文件预览'}</span>
            {previewContent && (
              <Tag color="blue">{previewContent.format?.toUpperCase?.() || 'TXT'}</Tag>
            )}
          </Space>
        }
        onCancel={onClosePreview}
        width={900}
        destroyOnClose
        footer={
          <div className={styles.previewFooter}>
            <Typography.Text type="secondary" className={styles.traceText}>
              {previewContent
                ? `${previewContent.content?.length ?? 0} 字符${
                    previewContent.source === 'milvus' ? ' · 来自知识库索引' : ''
                  }`
                : ''}
            </Typography.Text>
            <Space>
              <Button onClick={onClosePreview}>关闭</Button>
              <Button
                type="primary"
                icon={<DownloadOutlined />}
                loading={downloading}
                disabled={!previewContent?.content}
                onClick={onDownloadPreview}
              >
                下载全文
              </Button>
            </Space>
          </div>
        }
      >
        {previewLoading ? (
          <div className={styles.modalLoading}>
            <Spin />
          </div>
        ) : previewContent ? (
          <>
            {previewContent.truncated && (
              <Alert
                type="warning"
                showIcon
                message="内容较长，仅显示前 20 万字符"
                className={styles.previewAlert}
              />
            )}
            <pre className={styles.previewPre}>
              {previewContent.content || '（该文件无法解析为文本）'}
            </pre>
          </>
        ) : null}
      </Modal>

      {/* 评测轨迹沉淀为用例 */}
      <Modal
        open={!!promoteTarget}
        title="存为评测用例"
        onCancel={onClosePromote}
        onOk={onPromote}
        confirmLoading={promoteSubmitting}
        okText="沉淀用例"
        destroyOnClose
      >
        <Space direction="vertical" size={12} className={styles.promoteForm}>
          <Typography.Text type="secondary" className={styles.traceText}>
            问题：
            <Typography.Text strong>{promoteTarget?.question ?? ''}</Typography.Text>
          </Typography.Text>
          <div>
            <Typography.Text className={styles.traceText}>归属分组</Typography.Text>
            <Input
              value={promoteGroup}
              onChange={(e) => onPromoteGroupChange(e.target.value)}
              placeholder="如：故障类 / 协议类 / 校准规范类 / 安全合规类"
              className={styles.promoteInput}
            />
          </div>
          <div>
            <Typography.Text className={styles.traceText}>
              预期标准答案（可选，留空则用本次回答作为回归基线）
            </Typography.Text>
            <Input.TextArea
              value={promoteAnswer}
              onChange={(e) => onPromoteAnswerChange(e.target.value)}
              autoSize={{ minRows: 3, maxRows: 6 }}
              className={styles.promoteInput}
            />
          </div>
        </Space>
      </Modal>
    </>
  );
}
