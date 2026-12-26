import { Button, Empty, Segmented, Space, Spin, Switch, Tooltip, Typography, message } from 'antd';
import { ClusterOutlined, ExperimentOutlined } from '@ant-design/icons';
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

/** 智能问答（桌面）：左侧会话列表 + 右侧流式聊天区 */
export default function ChatPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const chat = useChat();

  return (
    <div className={styles.page}>
      {/* 左侧会话列表 */}
      <aside className={styles.sider}>
        <ConversationSidebar
          conversations={chat.conversations}
          currentId={chat.currentId}
          onSelect={chat.selectConversation}
          onCreate={chat.createConversation}
          onDelete={chat.deleteConversation}
        />
      </aside>

      {/* 右侧聊天主区 */}
      <div className={styles.main}>
        <div className={styles.header}>
          {chat.current ? (
            <Typography.Text
              strong
              className={styles.headerTitle}
              editable={{ onChange: chat.renameConversation, tooltip: '点击修改会话标题' }}
            >
              {chat.current.title}
            </Typography.Text>
          ) : (
            <Typography.Text strong className={styles.headerTitle}>
              新的对话
            </Typography.Text>
          )}
          <Space size={12} wrap>
            <Tooltip title="开启后，每轮问答会自动记录评测轨迹，回答下方出现「存为用例」按钮，可一键沉淀为回归用例">
              <Space size={6}>
                <Switch
                  size="small"
                  checked={chat.evalMode}
                  onChange={chat.setEvalMode}
                  disabled={chat.sending}
                />
                <Typography.Text className={styles.headerLabel}>评测模式</Typography.Text>
              </Space>
            </Tooltip>
            <Tooltip title="由调度 Agent 分派任务，检索 Agent 并行取证，撰写 Agent 生成答案，评审 Agent 核查并可退回返工；协作轨迹与答案会实时显示在本对话中，并随会话保存。详细介绍见「多 Agent 协作工作台」。">
              <Space size={6}>
                <ClusterOutlined />
                <Switch
                  size="small"
                  checked={chat.multi}
                  disabled={chat.sending}
                  onChange={(checked) => {
                    chat.setMulti(checked);
                    // 多 Agent 协作不支持附件：开启时清空已选附件，避免带附件进入协作链路
                    if (checked && chat.attachments.length > 0) {
                      chat.clearAttachments();
                      message.info('已清空附件：多 Agent 协作模式暂不支持附件');
                    }
                  }}
                />
                <Typography.Text className={styles.headerLabel}>多 Agent 协作</Typography.Text>
              </Space>
            </Tooltip>
            <Tooltip title="打开多 Agent 协作工作台：查看工作流拓扑、发起协作、回放历史轨迹">
              <Button
                size="small"
                type="link"
                className={styles.headerLink}
                onClick={() => navigate('/agents')}
              >
                协作工作台
              </Button>
            </Tooltip>
            <Segmented
              value={chat.mode}
              onChange={(value) => chat.changeMode(value as ChatMode)}
              options={[
                { label: '快速模式', value: 'fast' },
                { label: '智能模式', value: 'auto' },
                { label: '深度模式', value: 'deep' },
              ]}
            />
            {user?.role === 'ADMIN' && (
              <Tooltip title="把本会话在评测模式下记录的问答，一键跑成一次评测批次">
                <Button
                  size="small"
                  icon={<ExperimentOutlined />}
                  onClick={chat.evalConversation}
                  disabled={chat.currentId == null}
                >
                  评测本次对话
                </Button>
              </Tooltip>
            )}
          </Space>
        </div>

        <div className={styles.messages}>
          {chat.historyLoading ? (
            <div className={styles.loadingWrap}>
              <Spin tip="加载历史消息…" />
            </div>
          ) : chat.messages.length === 0 ? (
            <Empty description="开始提问吧，AI 将基于电表知识库为你解答" className={styles.emptyWrap} />
          ) : (
            chat.messages.map((msg) => (
              <MessageBubble
                key={msg.key}
                msg={msg}
                fileDict={chat.fileDict}
                evalMode={chat.evalMode}
                onOpenPreview={chat.openPreview}
                onPromote={chat.openPromote}
                onCopy={chat.copyAnswer}
                onRegenerate={chat.regenerate}
              />
            ))
          )}
          <div ref={chat.bottomRef} />
        </div>

        <ChatComposer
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
        />
      </div>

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
          navigate('/eval-dashboard');
        }}
      />
    </div>
  );
}
