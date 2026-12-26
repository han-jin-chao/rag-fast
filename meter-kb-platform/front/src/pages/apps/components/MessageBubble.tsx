import type { ReactNode } from 'react';
import { Collapse, Button, Space, Spin, Tag, Typography } from 'antd';
import {
  ClusterOutlined,
  CopyOutlined,
  PaperClipOutlined,
  RedoOutlined,
  ToolOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  MA_KIND_LABELS,
  TOOL_LABELS,
  childrenToText,
  findFileNames,
  linkifySources,
  type LocalMessage,
  type ToolTrace,
} from './chatShared';
import styles from '../Chat.module.css';

/** 轨迹条目标题：区分分流 / 告警 / 工具调用三种条目 */
function renderTraceLabel(tool: ToolTrace) {
  if (tool.warn) {
    return (
      <Typography.Text type="warning" className={styles.traceText}>
        {tool.warn}
      </Typography.Text>
    );
  }
  if (tool.agent) {
    const kindLabel = MA_KIND_LABELS[tool.kind ?? ''] ?? tool.kind ?? '';
    return (
      <Typography.Text className={styles.traceText}>
        <ClusterOutlined /> {tool.agent}
        {kindLabel ? ` · ${kindLabel}` : ''}
        {tool.next ? ` → ${tool.next}` : ''}
      </Typography.Text>
    );
  }
  if (tool.mode && !tool.name) {
    const routed = tool.mode === 'rag' ? '直接知识库回答' : 'Agent 深度处理';
    return (
      <Typography.Text type="secondary" className={styles.traceText}>
        已切换为{routed}
        {tool.reason ? `（${tool.reason}）` : ''}
      </Typography.Text>
    );
  }
  const label = TOOL_LABELS[tool.name ?? ''] ?? tool.name ?? '工具调用';
  const illegal = tool.valid === false;
  return (
    <Typography.Text
      type={illegal ? 'danger' : 'secondary'}
      className={styles.traceText}
    >
      <ToolOutlined /> {tool.step ? `第 ${tool.step} 步 · ` : ''}
      {label}
      {illegal
        ? ` · 动作非法（${tool.reason ?? '参数不合法'}）`
        : tool.valid === true
          ? ' · 动作合法'
          : ''}
      {tool.preview !== undefined || tool.result !== undefined ? ' · 已完成' : ' · 执行中…'}
    </Typography.Text>
  );
}

/** 轨迹条目内容：优先展示结果，其次入参，最后占位文案 */
function renderTraceContent(tool: ToolTrace) {
  if (tool.warn) {
    return (
      <Typography.Text type="warning" className={styles.traceText}>
        {tool.warn}
      </Typography.Text>
    );
  }
  if (tool.agent) {
    return <pre className={styles.tracePre}>{tool.text || '（无内容）'}</pre>;
  }
  if (tool.mode && !tool.name) {
    return (
      <Typography.Text type="secondary" className={styles.traceText}>
        {tool.reason ||
          (tool.mode === 'rag' ? '知识库命中，走纯 RAG 直答' : '知识库未命中，转 Agent 多工具排查')}
      </Typography.Text>
    );
  }
  const text = tool.preview ?? tool.result;
  if (text !== undefined) {
    return <pre className={styles.tracePre}>{text}</pre>;
  }
  if (tool.args) {
    return <pre className={styles.tracePre}>{tool.args}</pre>;
  }
  return (
    <Typography.Text type="secondary" className={styles.traceText}>
      工具执行中…
    </Typography.Text>
  );
}

interface MessageBubbleProps {
  msg: LocalMessage;
  /** 已登记文件名别名表：用于把回答中的来源文件渲染为可点击链接 */
  fileDict: Map<string, string>;
  /** 评测模式：回答下方展示「存为用例」入口 */
  evalMode: boolean;
  /** 点击来源文件名：打开全文预览 */
  onOpenPreview: (fileName: string) => void;
  /** 点击「存为用例」 */
  onPromote: (msg: LocalMessage) => void;
  /** 移动端：整条轨迹折成一行摘要，避免长轨迹把答案顶出首屏 */
  compactTrace?: boolean;
  /** 复制文本（回答操作条 + 代码块复制按钮共用） */
  onCopy?: (text: string) => void;
  /** 重新生成：用上一轮问题重跑 */
  onRegenerate?: () => void;
}

/** 单条消息气泡：用户消息右对齐，助手消息左对齐（含 Markdown / 轨迹 / 技能标签） */
export default function MessageBubble({
  msg,
  fileDict,
  evalMode,
  onOpenPreview,
  onPromote,
  compactTrace = false,
  onCopy,
  onRegenerate,
}: MessageBubbleProps) {
  if (msg.role === 'user') {
    return (
      <div className={`${styles.messageRow} ${styles.messageRowUser}`} key={msg.key}>
        {msg.attachments && msg.attachments.length > 0 && (
          <div className={styles.attachmentsRow}>
            <Space wrap>
              {msg.attachments.map((name) => (
                <Tag key={name} icon={<PaperClipOutlined />} color="blue">
                  {name}
                </Tag>
              ))}
            </Space>
          </div>
        )}
        <div className={styles.bubbleUser}>{msg.content}</div>
      </div>
    );
  }

  return (
    <div className={`${styles.messageRow} ${styles.messageRowAssistant}`} key={msg.key}>
      <div className={styles.assistantWrap}>
        {/* 技能标签：本轮由某个企业技能驱动时在回答上方醒目标示 */}
        {msg.skill && (
          <div className={styles.tools}>
            <Tag color="cyan">
              已加载技能：{msg.skill.name}
              {msg.skill.version ? ` v${msg.skill.version}` : ''}
            </Tag>
          </div>
        )}
        {/* 工具调用轨迹：小字折叠展示在回答上方（实时事件与历史 trace 共用） */}
        {msg.tools.length > 0 && (
          <div className={styles.tools}>
            <Collapse
              ghost
              size="small"
              items={
                compactTrace
                  ? [
                      {
                        key: 'trace',
                        label: (
                          <Typography.Text type="secondary" className={styles.traceText}>
                            工具调用 {msg.tools.length} 步 · 展开轨迹
                          </Typography.Text>
                        ),
                        children: (
                          <Collapse
                            ghost
                            size="small"
                            items={msg.tools.map((tool, index) => ({
                              key: index,
                              label: renderTraceLabel(tool),
                              children: renderTraceContent(tool),
                            }))}
                          />
                        ),
                      },
                    ]
                  : msg.tools.map((tool, index) => ({
                      key: index,
                      label: renderTraceLabel(tool),
                      children: renderTraceContent(tool),
                    }))
              }
            />
          </div>
        )}
        <div className={styles.bubbleAssistant}>
          {msg.content ? (
            <div className={`${styles.markdown}${msg.streaming ? ` ${styles.streamingCursor}` : ''}`}>
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                urlTransform={(url) => url}
                components={{
                  a: ({ href, children }) => {
                    if (href && href.startsWith('preview:')) {
                      const fileName = decodeURIComponent(href.slice('preview:'.length));
                      return (
                        <a
                          className={styles.fileLink}
                          onClick={(e) => {
                            e.preventDefault();
                            onOpenPreview(fileName);
                          }}
                        >
                          {children}
                        </a>
                      );
                    }
                    return (
                      <a href={href} target="_blank" rel="noreferrer">
                        {children}
                      </a>
                    );
                  },
                  // 代码块：右上角一键复制（长代码手动选中在手机上很难）
                  pre: ({ children }) => {
                    const text = childrenToText(children).trim();
                    return (
                      <div className={styles.codeBlock}>
                        {onCopy ? (
                          <Button
                            type="text"
                            size="small"
                            className={styles.codeCopy}
                            icon={<CopyOutlined />}
                            aria-label="复制代码"
                            onClick={() => onCopy(text)}
                          >
                            复制
                          </Button>
                        ) : null}
                        <pre>{children}</pre>
                      </div>
                    );
                  },
                  // 行内代码 / 代码块内的文件名同样渲染为可点击链接
                  code: ({ node, className, children, ...props }) => {
                    const text = childrenToText(children);
                    const hits = findFileNames(text, fileDict);
                    if (!hits.length) {
                      return (
                        <code className={className} {...props}>
                          {children}
                        </code>
                      );
                    }
                    const parts: ReactNode[] = [];
                    let cursor = 0;
                    hits.forEach((h, i) => {
                      if (h.start > cursor) {
                        parts.push(<span key={`t-${i}`}>{text.slice(cursor, h.start)}</span>);
                      }
                      parts.push(
                        <a
                          key={`a-${i}`}
                          className={styles.fileLink}
                          onClick={(e) => {
                            e.preventDefault();
                            onOpenPreview(h.name);
                          }}
                        >
                          {h.display}
                        </a>,
                      );
                      cursor = h.end;
                    });
                    if (cursor < text.length) {
                      parts.push(<span key="tail">{text.slice(cursor)}</span>);
                    }
                    return (
                      <code className={className} {...props}>
                        {parts}
                      </code>
                    );
                  },
                }}
              >
                {linkifySources(msg.content, fileDict)}
              </ReactMarkdown>
            </div>
          ) : msg.streaming ? (
            <Typography.Text type="secondary">
              <Spin size="small" /> 思考中…
            </Typography.Text>
          ) : (
            <Typography.Text type="secondary">（无回答内容）</Typography.Text>
          )}
        </div>
        {evalMode && msg.traceId && !msg.streaming && (
          <div className={styles.promoteRow}>
            {msg.promoted ? (
              <Tag color="green">已沉淀为评测用例</Tag>
            ) : (
              <Space size={8}>
                <Button
                  size="small"
                  type="link"
                  className={styles.promoteBtn}
                  onClick={() => onPromote(msg)}
                >
                  存为用例
                </Button>
                <Typography.Text type="secondary" className={styles.traceText}>
                  已记录评测轨迹 #{msg.traceId}
                </Typography.Text>
              </Space>
            )}
          </div>
        )}
        {/* 回答操作条：复制 / 重新生成（回答完成后才出现，避免和流式输出抢注意力） */}
        {!msg.streaming && msg.content && (onCopy || onRegenerate) ? (
          <div className={styles.answerActions}>
            {onCopy ? (
              <Button
                type="text"
                size="small"
                icon={<CopyOutlined />}
                className={styles.answerActionBtn}
                onClick={() => onCopy(msg.content)}
              >
                复制
              </Button>
            ) : null}
            {onRegenerate ? (
              <Button
                type="text"
                size="small"
                icon={<RedoOutlined />}
                className={styles.answerActionBtn}
                onClick={onRegenerate}
              >
                重新生成
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
