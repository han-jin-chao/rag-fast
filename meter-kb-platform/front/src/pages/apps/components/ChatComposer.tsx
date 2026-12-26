import type { KeyboardEvent } from 'react';
import { Button, Input, Space, Tag, Tooltip, Upload, message } from 'antd';
import { PaperClipOutlined, SendOutlined, StopOutlined } from '@ant-design/icons';
import {
  ATTACH_ACCEPT,
  MAX_ATTACH_BYTES,
  MAX_ATTACH_COUNT,
} from './chatShared';
import styles from '../Chat.module.css';

interface ChatComposerProps {
  input: string;
  setInput: (value: string) => void;
  sending: boolean;
  /** 多 Agent 协作模式：暂不支持附件 */
  multi: boolean;
  attachments: File[];
  onSend: () => void;
  onStop: () => void;
  onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => void;
  /** 选择附件：加入待发送列表（校验在 beforeUpload 内完成） */
  onPickFile: (file: File) => void;
  onRemoveFile: (index: number) => void;
  /** 追加根类名（移动端固定底部布局用） */
  className?: string;
  /**
   * 移动端输入区：单个圆角输入框 + 右侧唯一主操作（发送 / 停止），
   * 附件收成一个图标按钮。调研结论：一行排五个图标是工具栏，不是输入区。
   */
  mobile?: boolean;
}

/** 底部输入区：附件、输入框、发送 / 停止 */
export default function ChatComposer({
  input,
  setInput,
  sending,
  multi,
  attachments,
  onSend,
  onStop,
  onKeyDown,
  onPickFile,
  onRemoveFile,
  className,
  mobile = false,
}: ChatComposerProps) {
  const placeholder = sending
    ? 'AI 正在回答中…'
    : multi
      ? '多 Agent 协作：输入任务，调度/检索/撰写/评审将协同完成'
      : mobile
        ? '输入问题，可附带图片或文档'
        : '输入问题，Enter 发送，Shift+Enter 换行；可附带图片或文档';

  const uploadBtn = (
    <Upload
      accept={ATTACH_ACCEPT}
      multiple
      showUploadList={false}
      beforeUpload={(file) => {
        if (multi) {
          message.warning('多 Agent 协作模式暂不支持附件，如需附带资料请关闭该模式');
          return false;
        }
        if (file.size > MAX_ATTACH_BYTES) {
          message.error(`「${file.name}」超过 15MB，无法作为附件`);
          return false;
        }
        if (attachments.length >= MAX_ATTACH_COUNT) {
          message.error(`最多附带 ${MAX_ATTACH_COUNT} 个文件`);
          return false;
        }
        onPickFile(file);
        return false;
      }}
    >
      <Tooltip title={multi ? '多 Agent 协作模式暂不支持附件' : '附带图片或文档'}>
        <Button
          icon={<PaperClipOutlined />}
          disabled={sending || multi}
          aria-label="附带图片或文档"
          className={mobile ? styles.composerIconBtn : undefined}
        >
          {mobile ? null : '附件'}
        </Button>
      </Tooltip>
    </Upload>
  );

  const sendBtn = sending ? (
    <Tooltip title="停止生成">
      <Button
        danger
        icon={<StopOutlined />}
        onClick={onStop}
        aria-label="停止生成"
        className={mobile ? styles.composerIconBtn : undefined}
      >
        {mobile ? null : '停止'}
      </Button>
    </Tooltip>
  ) : (
    <Button
      type="primary"
      icon={<SendOutlined />}
      onClick={onSend}
      disabled={!input.trim()}
      aria-label="发送"
      className={mobile ? styles.composerIconBtn : undefined}
    >
      {mobile ? null : '发送'}
    </Button>
  );

  const textarea = (
    <Input.TextArea
      value={input}
      onChange={(e) => setInput(e.target.value)}
      onKeyDown={onKeyDown}
      placeholder={placeholder}
      autoSize={{ minRows: 1, maxRows: 5 }}
      disabled={sending}
      aria-label="输入问题"
    />
  );

  return (
    <div className={[styles.composer, className].filter(Boolean).join(' ')}>
      {attachments.length > 0 && (
        <div className={styles.composerAttachments}>
          <Space wrap>
            {attachments.map((file, index) => (
              <Tag
                key={`${file.name}-${index}`}
                closable
                onClose={() => onRemoveFile(index)}
                icon={<PaperClipOutlined />}
              >
                {file.name}
              </Tag>
            ))}
          </Space>
        </div>
      )}
      {mobile ? (
        <div className={styles.composerMobileRow}>
          {uploadBtn}
          {textarea}
          {sendBtn}
        </div>
      ) : (
        <>
          {textarea}
          <div className={styles.composerRow}>
            {uploadBtn}
            {sendBtn}
          </div>
        </>
      )}
    </div>
  );
}
