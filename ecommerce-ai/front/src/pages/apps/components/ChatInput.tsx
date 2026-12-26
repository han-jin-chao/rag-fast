import { Button, Input } from 'antd';
import { SendOutlined } from '@ant-design/icons';
import styles from './chat.module.css';

interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  sending: boolean;
  placeholder?: string;
  /** 移动端：贴底停靠，自适应安全区 */
  docked?: boolean;
}

/** 输入区：Enter 发送、Shift+Enter 换行，生成中禁用 */
export default function ChatInput({
  value,
  onChange,
  onSend,
  sending,
  placeholder,
  docked = false,
}: ChatInputProps) {
  // 手机端不提示键盘快捷键（没有物理键盘），文案更短
  const hint = placeholder ?? (docked ? '输入问题' : '输入问题，Enter 发送，Shift+Enter 换行');

  const textarea = (
    <Input.TextArea
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={hint}
      autoSize={{ minRows: docked ? 1 : 2, maxRows: 5 }}
      disabled={sending}
      aria-label="输入问题"
      onPressEnter={(e) => {
        // 手机端回车是换行，发送走按钮，避免软键盘误触发送
        if (!e.shiftKey && !docked) {
          e.preventDefault();
          onSend();
        }
      }}
    />
  );

  const sendBtn = (
    <Button
      type="primary"
      icon={<SendOutlined />}
      onClick={onSend}
      disabled={!value.trim() || sending}
      aria-label="发送"
      className={docked ? styles.composerSendIcon : undefined}
    >
      {docked ? null : '发送'}
    </Button>
  );

  return (
    <div className={`${styles.composer} ${docked ? styles.composerDocked : ''}`}>
      {docked ? (
        <div className={styles.composerRowDocked}>
          {textarea}
          {sendBtn}
        </div>
      ) : (
        <>
          {textarea}
          <div className={styles.composerActions}>{sendBtn}</div>
        </>
      )}
    </div>
  );
}
