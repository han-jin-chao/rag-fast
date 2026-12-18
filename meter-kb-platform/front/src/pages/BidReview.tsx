import { useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Empty,
  Input,
  Space,
  Typography,
  Upload,
  message,
} from 'antd';
import {
  DownloadOutlined,
  FileSearchOutlined,
  InboxOutlined,
  StopOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { bidReviewStream } from '../api/bidReview';

const { Dragger } = Upload;
const { Paragraph, Text } = Typography;

/** 投标文件 / 技术规范书合规审核：独立功能菜单，不依赖会话与 Agent 记忆 */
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
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <div>
            <Typography.Title level={4} style={{ marginBottom: 4 }}>
              <FileSearchOutlined style={{ marginRight: 8 }} />
              投标文件 / 技术规范书合规审核
            </Typography.Title>
            <Paragraph type="secondary" style={{ marginBottom: 0 }}>
              上传招标文件、投标文件或技术规范书，系统结合电表知识库输出：审核结论、关键技术要求提取、逐条合规核查表、高风险与缺失项清单、待补充材料。支持 docx / pdf / xlsx / pptx / txt 等格式。
            </Paragraph>
          </div>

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
            rows={2}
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

          <Space>
            <Button
              type="primary"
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
            {file && (
              <Text type="secondary">
                已选文件：{file.name}（{(file.size / 1024).toFixed(1)} KB）
              </Text>
            )}
          </Space>

          {error && <Alert type="error" showIcon message={error} />}
        </Space>
      </Card>

      <Card title="审核报告">
        {skillInfo && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message={`本次审核由技能《${skillInfo.name}》 v${skillInfo.version} 执行`}
            description="该技能提供版本化的审核规范与字数上限，输出沿用稳定的审核报告格式。"
          />
        )}
        {report ? (
          <div className="markdown-body">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{report}</ReactMarkdown>
          </div>
        ) : running ? (
          <Text type="secondary">正在解析文档、检索知识库依据并生成审核报告…</Text>
        ) : (
          <Empty description="上传文件并点击「开始审核」后，审核报告将在这里流式展示" />
        )}
      </Card>
    </div>
  );
}
