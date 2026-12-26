import { useEffect, useState } from 'react';
import { Alert, Button, Col, Empty, Input, Row, Select, Space, message } from 'antd';
import { RobotOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { deviceApi } from '../../../api/device';
import type { DeviceField, DeviceProtocol } from '../../../api/device';
import { SectionCard } from '../../../components/ui';
import { fieldLabelClass, unwrapData } from './common';
import AnalysisResult, { type AnalyzeResult } from './AnalysisResult';
import styles from './AnalysisTab.module.css';

/** 协议 request / response 字段定义 */
type ProtocolFields = {
  name: string;
  endian: string;
  request: DeviceField[];
  response: DeviceField[];
};

/** 无协议字段时回退的默认示例报文 */
const DEFAULT_EXAMPLE_HEX = '010300000002C40B';

/** 依据 request 字段长度拼一个示例 Hex；无字段时返回空串 */
function buildExampleHex(fields: DeviceField[]): string {
  if (!fields.length) return '';
  return [...fields]
    .sort((a, b) => (a.offset ?? 0) - (b.offset ?? 0))
    .map((f) => {
      const len = Math.max(1, Math.floor(Number(f.length) || 1));
      const def = String(f.defaultValue ?? '').replace(/[^0-9a-f]/gi, '');
      if (def.length === len * 2) return def.toUpperCase();
      return '00'.repeat(len);
    })
    .join('');
}

/** Tab4：报文分析（选协议 → 粘贴 / 生成 Hex → AI 解读） */
export default function AnalysisTab() {
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [protocolId, setProtocolId] = useState<number | undefined>(undefined);
  const [section, setSection] = useState<'request' | 'response'>('response');
  const [hex, setHex] = useState('');
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [exampleLoading, setExampleLoading] = useState(false);
  const [result, setResult] = useState<AnalyzeResult | null>(null);
  const [guideVisible, setGuideVisible] = useState(true);
  const [guideOpen, setGuideOpen] = useState(true);

  useEffect(() => {
    deviceApi
      .protocols()
      .then(setProtocols)
      .catch(() => setProtocols([]));
  }, []);

  /** 生成当前协议的示例报文：优先按 request 字段长度拼接，否则用默认示例 */
  const buildExample = async (): Promise<string> => {
    if (protocolId) {
      try {
        const data = await unwrapData<ProtocolFields>(
          deviceApi.protocolFields(protocolId, 'request'),
        );
        const built = buildExampleHex(data?.request ?? []);
        if (built) return built;
      } catch {
        /* 回退默认示例 */
      }
    }
    return DEFAULT_EXAMPLE_HEX;
  };

  /** 核心分析逻辑，支持外部传入报文（示例一键分析时 hex state 尚未更新） */
  const runAnalyze = async (rawHex: string) => {
    if (!protocolId) {
      message.warning('请选择协议');
      return;
    }
    if (!rawHex.trim()) {
      message.warning('请输入十六进制报文');
      return;
    }
    setLoading(true);
    try {
      setResult(
        await unwrapData<AnalyzeResult>(
          deviceApi.analyzeFrame({
            specId: protocolId,
            section,
            hex: rawHex.trim(),
            question: question.trim() || undefined,
          }),
        ),
      );
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  };

  const handleAnalyze = () => runAnalyze(hex);

  /** 仅填入示例报文 */
  const handleFillExample = async () => {
    setExampleLoading(true);
    try {
      const example = await buildExample();
      setHex(example);
      message.success('已填入示例报文');
    } finally {
      setExampleLoading(false);
    }
  };

  /** 一键填入示例并触发分析 */
  const handleExampleAndAnalyze = async () => {
    setExampleLoading(true);
    let example = '';
    try {
      example = await buildExample();
      setHex(example);
    } finally {
      setExampleLoading(false);
    }
    await runAnalyze(example);
  };

  return (
    <SectionCard title="报文分析" description="对收发报文做 AI 解读，提取字段与结论辅助定位问题">
      <Space direction="vertical" size={16} className={styles.fullWidth}>
        {guideVisible ? (
          <Alert
            type="info"
            showIcon
            closable
            onClose={() => setGuideVisible(false)}
            message={
              <Space size={8} wrap>
                <span className={styles.guideTitle}>使用引导：三步完成报文分析</span>
                <Button
                  type="link"
                  size="small"
                  className={styles.inlineLink}
                  onClick={() => setGuideOpen((v) => !v)}
                >
                  {guideOpen ? '收起' : '展开'}
                </Button>
              </Space>
            }
            description={
              guideOpen ? (
                <ol className={styles.guideList}>
                  <li>选协议：在下方选择要分析的协议（决定字段定义与校验规则）。</li>
                  <li>
                    粘贴 Hex 报文（如 <code>010300000002C40B</code>），可点「填入示例」快速生成。
                  </li>
                  <li>
                    点「AI 分析」；如需追问，可在「问题」框里补充，如“为什么 CRC 校验不通过”。
                  </li>
                </ol>
              ) : null
            }
          />
        ) : null}

        <Row gutter={[12, 12]}>
          <Col xs={24} sm={8}>
            <div className={fieldLabelClass}>协议</div>
            <Select
              className={styles.control}
              value={protocolId}
              onChange={setProtocolId}
              placeholder="选择协议"
              showSearch
              optionFilterProp="label"
              options={protocols.map((p) => ({ value: p.id, label: p.name }))}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div className={fieldLabelClass}>section</div>
            <Select
              className={styles.control}
              value={section}
              onChange={setSection}
              options={[
                { value: 'request', label: 'request 请求' },
                { value: 'response', label: 'response 响应' },
              ]}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div className={fieldLabelClass}>问题（可选）</div>
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="例如：为什么校验不通过"
            />
          </Col>
        </Row>

        <div>
          <div className={styles.hexHeader}>
            <span className={fieldLabelClass}>十六进制报文</span>
            <Button
              size="small"
              icon={<ThunderboltOutlined />}
              loading={exampleLoading}
              onClick={handleFillExample}
            >
              填入示例
            </Button>
          </div>
          <Input.TextArea
            rows={5}
            value={hex}
            onChange={(e) => setHex(e.target.value)}
            className={`mono ${styles.hexInput}`}
            placeholder="粘贴十六进制报文，或点右上「填入示例」"
          />
        </div>

        <div>
          <Button
            type="primary"
            icon={<RobotOutlined />}
            loading={loading}
            onClick={handleAnalyze}
          >
            AI 分析
          </Button>
        </div>

        {result ? (
          <AnalysisResult result={result} />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            className={styles.emptyWrap}
            description={
              <Space direction="vertical" size={4}>
                <span>还没有分析结果</span>
                <span className={styles.hintText}>
                  选择协议 → 粘贴 Hex 报文（或点「填入示例」）→ 点「AI 分析」
                </span>
              </Space>
            }
          >
            <Button
              type="primary"
              icon={<RobotOutlined />}
              loading={loading || exampleLoading}
              onClick={handleExampleAndAnalyze}
            >
              填入示例并分析
            </Button>
          </Empty>
        )}
      </Space>
    </SectionCard>
  );
}
