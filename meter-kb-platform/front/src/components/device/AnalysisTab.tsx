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
  Table,
  Tag,
  message,
} from 'antd';
import { RobotOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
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

/** 诊断级别 → Tag 颜色 */
function levelMeta(level: string): { color: string; label: string } {
  const lv = level.toLowerCase();
  if (lv === 'error' || lv === 'fail' || lv === 'fatal') return { color: 'red', label: '错误' };
  if (lv === 'warn' || lv === 'warning') return { color: 'orange', label: '警告' };
  if (lv === 'info') return { color: 'blue', label: '信息' };
  return { color: 'default', label: level };
}

/** Tab3：报文分析 */
export default function AnalysisTab() {
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [protocolId, setProtocolId] = useState<number | undefined>(undefined);
  const [section, setSection] = useState<'request' | 'response'>('response');
  const [hex, setHex] = useState('');
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<AnalyzeResult | null>(null);

  useEffect(() => {
    deviceApi
      .protocols()
      .then(setProtocols)
      .catch(() => setProtocols([]));
  }, []);

  const handleAnalyze = async () => {
    if (!protocolId) {
      message.warning('请选择协议');
      return;
    }
    if (!hex.trim()) {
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
            hex: hex.trim(),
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

  const diagColumns: ColumnsType<DiagnosticItem> = [
    {
      title: '级别',
      dataIndex: 'level',
      width: 90,
      render: (value: string) => {
        const meta = levelMeta(value);
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '字段',
      dataIndex: 'field',
      width: 150,
      render: (value?: string) => value || '—',
    },
    { title: '信息', dataIndex: 'message' },
  ];

  return (
    <Card style={{ borderRadius: 8 }}>
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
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
          <div style={fieldLabelStyle}>十六进制报文</div>
          <Input.TextArea
            rows={5}
            value={hex}
            onChange={(e) => setHex(e.target.value)}
            style={{ fontFamily: HEX_FONT_FAMILY, letterSpacing: '0.08em' }}
            placeholder="粘贴十六进制报文"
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
              message={result.advice || (result.valid ? '报文校验通过' : '报文校验未通过')}
            />
            {result.errors.length || result.warnings.length ? (
              <Alert
                type={result.errors.length ? 'error' : 'warning'}
                showIcon
                message="解析诊断"
                description={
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
                }
              />
            ) : null}

            {result.diagnostics?.length ? (
              <Card size="small" title="诊断列表">
                <Table<DiagnosticItem>
                  rowKey={(_, index) => String(index ?? 0)}
                  size="small"
                  columns={diagColumns}
                  dataSource={result.diagnostics}
                  pagination={false}
                  locale={{ emptyText: '无诊断' }}
                />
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
            description="输入报文后点击「AI 分析」"
            style={{ padding: '24px 0' }}
          />
        )}
      </Space>
    </Card>
  );
}
