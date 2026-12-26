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

/** 投标合规审核（移动）：表单单列 + 触控 ≥44px + 报告卡片流，无横向滚动 */
export default function BidReviewMobile() {
  const [file, setFile] = useState<File | null>(null);
  const [requirements, setRequirements] = useState('');
  const [report, setReport] = useState('');
  const [running, setRunning] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState('');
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
      description="上传文件后流式生成合规审核报告，需人工确认后执行"
    >
      <div className={styles.mobilePage}>
        <SectionCard
          title="上传文件"
          description="支持 docx / pdf / xlsx / pptx / txt 等格式，单次一个文件"
        >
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
            <p className="ant-upload-hint">文件仅用于本次审核，不会写入知识库</p>
          </Dragger>
          {file && (
            <div className={styles.mobileFileMeta}>
              已选文件：{file.name}（{(file.size / 1024).toFixed(1)} KB）
            </div>
          )}
        </SectionCard>

        <SectionCard title="审核要求">
          <Space direction="vertical" size={12} className={styles.actions}>
            <Input.TextArea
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

            <div className={styles.mobileActions}>
              <Button
                type="primary"
                block
                className={styles.touchBtn}
                icon={<FileSearchOutlined />}
                loading={running}
                onClick={handleStart}
              >
                开始审核
              </Button>
              {running && (
                <Button
                  block
                  className={styles.touchBtn}
                  icon={<StopOutlined />}
                  onClick={handleStop}
                >
                  停止
                </Button>
              )}
              {report && !running && (
                <Button
                  block
                  className={styles.touchBtn}
                  icon={<DownloadOutlined />}
                  onClick={handleDownload}
                >
                  下载报告（Markdown）
                </Button>
              )}
            </div>

            {error && <Alert type="error" showIcon message={error} />}
          </Space>
        </SectionCard>

        <SectionCard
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
