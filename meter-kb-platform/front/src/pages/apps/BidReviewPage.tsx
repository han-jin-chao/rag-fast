import { useRef, useState } from 'react';
import { Alert, Button, Checkbox, Input, Space, Typography, Upload, message } from 'antd';
import {
  DownloadOutlined,
  FileSearchOutlined,
  InboxOutlined,
  StopOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { bidReviewStream } from '../../api/bidReview';
import styles from './BidReview.module.css';

const { Dragger } = Upload;

/** 投标文件 / 技术规范书合规审核（桌面）：上传 → 流式生成报告 → 下载，独立功能菜单，不依赖会话与 Agent 记忆 */
export default function BidReviewPage() {
  const [file, setFile] = useState<File | null>(null);
  const [requirements, setRequirements] = useState('');
  const [report, setReport] = useState('');
  const [running, setRunning] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState('');
  // 本次审核命中的企业技能（由后端在 SSE 中下发），用于在报告上方醒目标识
  const [skillInfo, setSkillInfo] = useState<{ name: string; version: string } | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const handleStart = async () => {
    if (!file) {
      message.warning('请先上传需要审核的投标文件或技术规范书');
      return;
    }
    if (running) return;
    if (!confirmed) {
      message.warning('请先勾选人工确认，再开始审核');
      return;
    }
    setRunning(true);
    setReport('');
    setError('');
    setSkillInfo(null);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await bidReviewStream(
        file,
        requirements,
        (event) => {
          if (event.type === 'delta' && event.content) {
            setReport((prev) => prev + event.content);
          } else if (event.type === 'skill') {
            setSkillInfo({ name: event.skillName, version: event.skillVersion });
          } else if (event.type === 'error') {
            setError(event.message || '审核失败');
          }
        },
        controller.signal,
        confirmed,
      );
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        setError((e as Error).message || '审核失败，请稍后重试');
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleDownload = () => {
    if (!report) return;
    const blob = new Blob([report], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const base = (file?.name || '投标审核报告').replace(/\.[^.]+$/, '');
    a.download = `${base}-合规审核报告.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <PageContainer
      title="投标合规审核"
      description="上传招标文件、投标文件或技术规范书，结合电表知识库输出审核结论、关键技术要求提取、逐条合规核查表、高风险与缺失项清单、待补充材料。"
    >
      <div className={styles.workspace}>
        <SectionCard
          className={styles.reportCard}
          title={
            <>
              <FileSearchOutlined className={styles.titleIcon} />
              上传与审核要求
            </>
          }
          description="支持 docx / pdf / xlsx / pptx / txt 等格式，单次审核一个文件，文件仅用于本次审核"
        >
          <div className={styles.form}>
            <Dragger
              accept=".docx,.pdf,.txt,.md,.xlsx,.xls,.pptx,.csv"
              maxCount={1}
              beforeUpload={(f) => {
                setFile(f as File);
                setError('');
                return false;
              }}
              onRemove={() => {
                setFile(null);
                return true;
              }}
              fileList={file ? [{ uid: '-1', name: file.name, status: 'done' }] : []}
            >
              <p className="ant-upload-drag-icon">
                <InboxOutlined />
              </p>
              <p className="ant-upload-text">点击或拖拽文件到此区域上传</p>
              <p className="ant-upload-hint">单次审核一个文件，文件仅用于本次审核，不会写入知识库</p>
            </Dragger>

            <Input.TextArea
              className={styles.requirements}
              rows={3}
              placeholder="补充审核要求（可选），例如：重点核查计量精度等级、通信协议 DL/T 645/698、费控功能与检定要求"
              value={requirements}
              onChange={(e) => setRequirements(e.target.value)}
              disabled={running}
            />

            <Alert
              type="warning"
              showIcon
              message="该审核结果属于辅助决策，需由复核员或管理员人工确认"
            />
            <Checkbox
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
              disabled={running}
            >
              我已核对上传文件与补充要求，确认开始审核并记录本次人工确认
            </Checkbox>

            <Space className={styles.actions} wrap>
              <Button
                type="primary"
                className={styles.primaryBtn}
                icon={<FileSearchOutlined />}
                loading={running}
                onClick={handleStart}
              >
                开始审核
              </Button>
              {running && (
                <Button icon={<StopOutlined />} onClick={handleStop}>
                  停止
                </Button>
              )}
              {report && !running && (
                <Button icon={<DownloadOutlined />} onClick={handleDownload}>
                  下载报告（Markdown）
                </Button>
              )}
            </Space>

            {file && (
              <Typography.Text type="secondary" className={styles.fileMeta}>
                已选文件：{file.name}（{(file.size / 1024).toFixed(1)} KB）
              </Typography.Text>
            )}

            {error && <Alert type="error" showIcon message={error} />}
          </div>
        </SectionCard>

        <SectionCard
          className={styles.reportCard}
          title="审核报告"
          extra={
            skillInfo ? (
              <StatusTag tone="info">
                技能《{skillInfo.name}》 v{skillInfo.version}
              </StatusTag>
            ) : null
          }
        >
          {skillInfo && (
            <Alert
              className={styles.skillBanner}
              type="info"
              showIcon
              message={`本次审核由技能《${skillInfo.name}》 v${skillInfo.version} 执行`}
              description="该技能提供版本化的审核规范与字数上限，输出沿用稳定的审核报告格式。"
            />
          )}
          {report ? (
            <div className={styles.markdown}>
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{report}</ReactMarkdown>
            </div>
          ) : running ? (
            <Typography.Text type="secondary">
              正在解析文档、检索知识库依据并生成审核报告…
            </Typography.Text>
          ) : (
            <EmptyState
              title="暂无审核报告"
              description="上传文件并点击「开始审核」后，审核报告将在这里流式展示"
            />
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
