import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Button,
  Drawer,
  Empty,
  Segmented,
  Space,
  Spin,
  Switch,
  Tooltip,
  Typography,
  message,
} from 'antd';
import {
  ClusterOutlined,
  ExperimentOutlined,
  MenuOutlined,
  VerticalAlignBottomOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import type { ChatMode } from '../../api/types';
import { useAuth } from '../../context/AuthContext';
import EvalRunReportModal from '../../components/EvalRunReportModal';
import ConversationSidebar from './components/ConversationSidebar';
import MessageBubble from './components/MessageBubble';
import ChatComposer from './components/ChatComposer';
import ChatModals from './components/ChatModals';
import { useChat } from './components/useChat';
import styles from './Chat.module.css';

/** 空会话时的引导问题：点一下填进输入框，降低「不知道问什么」的门槛 */
const SUGGESTIONS = [
  'DL/T 645 和 DL/T 698 规约有什么区别？',
  '电能表误差超差的原因有哪些？',
  '现场电表报 Err-08 怎么排查？',
  'DTZ1352 的额定电压是多少？',
];

/** 智能问答（移动）：全屏对话流 + 底部固定输入框 + 会话抽屉 */
export default function ChatMobile() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const chat = useChat();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [showJump, setShowJump] = useState(false);

  /** 上滑超过一屏高度时，显示「回到最新」入口 */
  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowJump(distance > 240);
  }, []);

  const scrollToLatest = useCallback(() => {
    chat.bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    setShowJump(false);
  }, [chat.bottomRef]);

  // 切换会话后回到底部，避免停在上一个会话的滚动位置
  useEffect(() => {
    setShowJump(false);
    chat.bottomRef.current?.scrollIntoView({ block: 'end' });
  }, [chat.currentId, chat.bottomRef]);

  return (
    <div className={styles.mobilePage}>
      {/* 顶部工具条：会话抽屉 + 标题 + 模式 */}
      <div className={styles.mobileToolbar}>
        <Button
          className={styles.mobileIconBtn}
          icon={<MenuOutlined />}
          aria-label="打开会话列表"
          onClick={() => setDrawerOpen(true)}
        />
        {chat.current ? (
          <Typography.Text
            strong
            ellipsis
            className={styles.mobileTitle}
            editable={{ onChange: chat.renameConversation, tooltip: '点击修改会话标题' }}
          >
            {chat.current.title}
          </Typography.Text>
        ) : (
          <Typography.Text strong className={styles.mobileTitle}>
            新的对话
          </Typography.Text>
        )}
        <Segmented
          size="small"
          value={chat.mode}
          onChange={(value) => chat.changeMode(value as ChatMode)}
          options={[
            { label: '快速', value: 'fast' },
            { label: '智能', value: 'auto' },
            { label: '深度', value: 'deep' },
          ]}
        />
      </div>

      {/* 全屏对话流：单列气泡；上滑看历史时不再被流式输出拽回底部 */}
      <div className={styles.mobileMessagesWrap}>
        <div className={styles.mobileMessages} ref={scrollRef} onScroll={handleScroll}>
          {chat.historyLoading ? (
            <div className={styles.loadingWrap}>
              <Spin tip="加载历史消息…" />
            </div>
          ) : chat.messages.length === 0 ? (
            <div className={styles.emptyWrap}>
              <Empty description="开始提问吧，AI 将基于电表知识库为你解答" />
              <div className={styles.suggests}>
                {SUGGESTIONS.map((q) => (
                  <Button
                    key={q}
                    size="small"
                    className={styles.suggestBtn}
                    onClick={() => chat.setInput(q)}
                  >
                    {q}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            chat.messages.map((msg) => (
              <MessageBubble
                key={msg.key}
                msg={msg}
                fileDict={chat.fileDict}
                evalMode={chat.evalMode}
                onOpenPreview={chat.openPreview}
                onPromote={chat.openPromote}
                compactTrace
                onCopy={chat.copyAnswer}
                onRegenerate={chat.regenerate}
              />
            ))
          )}
          <div ref={chat.bottomRef} />
        </div>
        {showJump ? (
          <Button
            className={styles.jumpLatest}
            size="small"
            icon={<VerticalAlignBottomOutlined />}
            onClick={scrollToLatest}
          >
            最新
          </Button>
        ) : null}
      </div>

      {/* 底部固定输入框（适配安全区） */}
      <ChatComposer
        className={styles.mobileComposer}
        input={chat.input}
        setInput={chat.setInput}
        sending={chat.sending}
        multi={chat.multi}
        attachments={chat.attachments}
        onSend={chat.send}
        onStop={chat.stop}
        onKeyDown={chat.onKeyDown}
        onPickFile={chat.addAttachment}
        onRemoveFile={chat.removeAttachment}
        mobile
      />

      {/* 会话列表 + 设置，收进抽屉 */}
      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        placement="left"
        width={300}
        title="会话与设置"
        destroyOnHidden
      >
        <ConversationSidebar
          conversations={chat.conversations}
          currentId={chat.currentId}
          onSelect={(conv) => {
            setDrawerOpen(false);
            void chat.selectConversation(conv);
          }}
          onCreate={() => {
            setDrawerOpen(false);
            void chat.createConversation();
          }}
          onDelete={chat.deleteConversation}
        />

        <div className={styles.mobileSettings}>
          <Typography.Text type="secondary" className={styles.settingsTitle}>
            问答设置
          </Typography.Text>
          <Space direction="vertical" size={12} className={styles.settingsBody}>
            <Tooltip title="开启后，每轮问答会自动记录评测轨迹，回答下方出现「存为用例」按钮，可一键沉淀为回归用例">
              <Space size={8}>
                <Switch
                  size="small"
                  checked={chat.evalMode}
                  onChange={chat.setEvalMode}
                  disabled={chat.sending}
                />
                <Typography.Text>评测模式</Typography.Text>
              </Space>
            </Tooltip>
            <Tooltip title="由调度/检索/撰写/评审多角色协作完成；协作轨迹与答案会实时显示在本对话中">
              <Space size={8}>
                <ClusterOutlined />
                <Switch
                  size="small"
                  checked={chat.multi}
                  disabled={chat.sending}
                  onChange={(checked) => {
                    chat.setMulti(checked);
                    if (checked && chat.attachments.length > 0) {
                      chat.clearAttachments();
                      message.info('已清空附件：多 Agent 协作模式暂不支持附件');
                    }
                  }}
                />
                <Typography.Text>多 Agent 协作</Typography.Text>
              </Space>
            </Tooltip>
            <Button
              block
              icon={<ClusterOutlined />}
              onClick={() => {
                setDrawerOpen(false);
                navigate('/m/agents');
              }}
            >
              多 Agent 协作工作台
            </Button>
            {user?.role === 'ADMIN' && (
              <Tooltip title="把本会话在评测模式下记录的问答，一键跑成一次评测批次">
                <Button
                  block
                  icon={<ExperimentOutlined />}
                  onClick={() => {
                    setDrawerOpen(false);
                    void chat.evalConversation();
                  }}
                  disabled={chat.currentId == null}
                >
                  评测本次对话
                </Button>
              </Tooltip>
            )}
          </Space>
        </div>
      </Drawer>

      <ChatModals
        preview={chat.preview}
        previewContent={chat.previewContent}
        previewLoading={chat.previewLoading}
        downloading={chat.downloading}
        onClosePreview={() => chat.setPreview(null)}
        onDownloadPreview={chat.downloadPreview}
        promoteTarget={chat.promoteTarget}
        promoteGroup={chat.promoteGroup}
        promoteAnswer={chat.promoteAnswer}
        promoteSubmitting={chat.promoteSubmitting}
        onPromoteGroupChange={chat.setPromoteGroup}
        onPromoteAnswerChange={chat.setPromoteAnswer}
        onClosePromote={() => chat.setPromoteTarget(null)}
        onPromote={chat.promote}
      />

      <EvalRunReportModal
        runId={chat.convReportRunId}
        title="本次对话评测结果"
        onClose={() => chat.setConvReportRunId(null)}
        onViewReport={() => {
          chat.setConvReportRunId(null);
          navigate('/m/eval-dashboard');
        }}
      />
    </div>
  );
}
