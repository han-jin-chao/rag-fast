import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Tag,
  message,
} from 'antd';
import { RobotOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { deviceApi } from '../../api/device';
import type { DeviceField, DeviceProtocol } from '../../api/device';
import { FieldsTable, HEX_FONT_FAMILY, fieldLabelStyle, unwrapData } from './common';

type DiagnosticItem = { level: string; message: string; field?: string };

type AnalyzeResult = {
  section: string;
  specName: string;
  fields: DeviceField[];
  errors: string[];
  warnings: string[];
  valid: boolean;
  advice?: string | null;
  diagnostics?: DiagnosticItem[];
  suggestions?: string[];
};

/** 协议 request / response 字段定义 */
type ProtocolFields = {
  name: string;
  endian: string;
  request: DeviceField[];
  response: DeviceField[];
};

/** 无协议字段时回退的默认示例报文 */
const DEFAULT_EXAMPLE_HEX = '010300000002C40B';

/** 诊断级别 → Tag 颜色 */
function levelMeta(level: string): { color: string; label: string } {
  const lv = level.toLowerCase();
  if (lv === 'error' || lv === 'fail' || lv === 'fatal') return { color: 'red', label: '错误' };
  if (lv === 'warn' || lv === 'warning') return { color: 'orange', label: '警告' };
  if (lv === 'info') return { color: 'blue', label: '信息' };
  return { color: 'default', label: level };
}

/** 诊断级别归组：错误 / 警告 / 信息 */
function diagGroupOf(level: string): 'error' | 'warn' | 'info' {
  const lv = level.toLowerCase();
  if (lv === 'error' || lv === 'fail' || lv === 'fatal') return 'error';
  if (lv === 'warn' || lv === 'warning') return 'warn';
  return 'info';
}

const DIAG_GROUPS: { key: 'error' | 'warn' | 'info'; label: string; color: string }[] = [
  { key: 'error', label: '错误', color: 'red' },
  { key: 'warn', label: '警告', color: 'orange' },
  { key: 'info', label: '信息', color: 'blue' },
];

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

/** Tab3：报文分析 */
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
    <Card style={{ borderRadius: 8 }}>
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        {guideVisible ? (
          <Alert
            type="info"
            showIcon
            closable
            onClose={() => setGuideVisible(false)}
            message={
              <Space size={8} wrap>
                <span style={{ fontWeight: 600 }}>使用引导：三步完成报文分析</span>
                <Button
                  type="link"
                  size="small"
                  style={{ padding: 0, height: 'auto' }}
                  onClick={() => setGuideOpen((v) => !v)}
                >
                  {guideOpen ? '收起' : '展开'}
                </Button>
              </Space>
            }
            description={
              guideOpen ? (
                <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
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
            <div style={fieldLabelStyle}>协议</div>
            <Select
              style={{ width: '100%' }}
              value={protocolId}
              onChange={setProtocolId}
              placeholder="选择协议"
              showSearch
              optionFilterProp="label"
              options={protocols.map((p) => ({ value: p.id, label: p.name }))}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div style={fieldLabelStyle}>section</div>
            <Select
              style={{ width: '100%' }}
              value={section}
              onChange={setSection}
              options={[
                { value: 'request', label: 'request 请求' },
                { value: 'response', label: 'response 响应' },
              ]}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div style={fieldLabelStyle}>问题（可选）</div>
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="例如：为什么校验不通过"
            />
          </Col>
        </Row>
        <div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: 4,
            }}
          >
            <span style={fieldLabelStyle}>十六进制报文</span>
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
            style={{ fontFamily: HEX_FONT_FAMILY, letterSpacing: '0.08em' }}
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
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Alert
              type={result.valid ? 'success' : 'error'}
              showIcon
              message={result.valid ? '报文校验通过' : '报文校验未通过'}
              description={
                result.errors.length || result.warnings.length ? (
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {result.errors.map((e, i) => (
                      <li key={`e-${i}`} style={{ color: '#cf1322' }}>
                        {e}
                      </li>
                    ))}
                    {result.warnings.map((w, i) => (
                      <li key={`w-${i}`} style={{ color: '#d46b08' }}>
                        {w}
                      </li>
                    ))}
                  </ul>
                ) : (
                  '未发现解析问题'
                )
              }
            />

            {result.advice ? (
              <div
                style={{
                  background: '#e6f4ff',
                  border: '1px solid #91caff',
                  borderRadius: 8,
                  padding: '12px 16px',
                }}
              >
                <div style={{ fontWeight: 600, marginBottom: 4 }}>AI 建议</div>
                <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>{result.advice}</div>
              </div>
            ) : null}

            {result.diagnostics?.length ? (
              <Card size="small" title={`诊断列表（${result.diagnostics.length}）`}>
                <Space direction="vertical" size={12} style={{ width: '100%' }}>
                  {DIAG_GROUPS.map((group) => {
                    const items = result.diagnostics!.filter(
                      (d) => diagGroupOf(d.level) === group.key,
                    );
                    if (!items.length) return null;
                    return (
                      <div key={group.key}>
                        <Tag color={group.color}>
                          {group.label}（{items.length}）
                        </Tag>
                        <ul style={{ margin: '6px 0 0', paddingLeft: 18, lineHeight: 1.9 }}>
                          {items.map((d, i) => (
                            <li key={i}>
                              {d.field ? <Tag>{d.field}</Tag> : null}
                              {d.message}
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </Space>
              </Card>
            ) : null}

            {result.suggestions?.length ? (
              <Card size="small" title="优化建议">
                <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
                  {result.suggestions.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ol>
              </Card>
            ) : null}

            <Card size="small" title={`字段解析（${result.section} · ${result.specName}）`}>
              <FieldsTable fields={result.fields} showValue />
            </Card>
          </Space>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <Space direction="vertical" size={4}>
                <span>还没有分析结果</span>
                <span style={{ color: '#8c8c8c', fontSize: 12 }}>
                  选择协议 → 粘贴 Hex 报文（或点「填入示例」）→ 点「AI 分析」
                </span>
              </Space>
            }
            style={{ padding: '24px 0' }}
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
    </Card>
  );
}