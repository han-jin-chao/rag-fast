import { Alert, Card, Space, Tag } from 'antd';
import type { DeviceField } from '../../../api/device';
import { StatusTag } from '../../../components/ui';
import { DiagList, FieldsTable } from './common';
import styles from './AnalysisTab.module.css';

type DiagnosticItem = { level: string; message: string; field?: string };

/** AI 分析结果（与后端 /api/device/frame/analyze 契约一致） */
export type AnalyzeResult = {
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

/** 诊断级别归组：错误 / 警告 / 信息 */
function diagGroupOf(level: string): 'error' | 'warn' | 'info' {
  const lv = level.toLowerCase();
  if (lv === 'error' || lv === 'fail' || lv === 'fatal') return 'error';
  if (lv === 'warn' || lv === 'warning') return 'warn';
  return 'info';
}

const DIAG_GROUPS: {
  key: 'error' | 'warn' | 'info';
  label: string;
  tone: 'error' | 'warning' | 'info';
}[] = [
  { key: 'error', label: '错误', tone: 'error' },
  { key: 'warn', label: '警告', tone: 'warning' },
  { key: 'info', label: '信息', tone: 'info' },
];

interface AnalysisResultProps {
  result: AnalyzeResult;
}

/** 报文分析结果区：校验结论、AI 建议、诊断列表、优化建议与字段解析 */
export default function AnalysisResult({ result }: AnalysisResultProps) {
  return (
    <Space direction="vertical" size={16} className={styles.fullWidth}>
      <Alert
        type={result.valid ? 'success' : 'error'}
        showIcon
        message={result.valid ? '报文校验通过' : '报文校验未通过'}
        description={
          result.errors.length || result.warnings.length ? (
            <DiagList errors={result.errors} warnings={result.warnings} />
          ) : (
            '未发现解析问题'
          )
        }
      />

      {result.advice ? (
        <div className={styles.adviceBox}>
          <div className={styles.adviceTitle}>AI 建议</div>
          <div className={styles.adviceText}>{result.advice}</div>
        </div>
      ) : null}

      {result.diagnostics?.length ? (
        <Card size="small" title={`诊断列表（${result.diagnostics.length}）`}>
          <Space direction="vertical" size={12} className={styles.fullWidth}>
            {DIAG_GROUPS.map((group) => {
              const items = result.diagnostics!.filter((d) => diagGroupOf(d.level) === group.key);
              if (!items.length) return null;
              return (
                <div key={group.key}>
                  <StatusTag tone={group.tone}>
                    {group.label}（{items.length}）
                  </StatusTag>
                  <ul className={styles.diagList}>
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
          <ol className={styles.suggestList}>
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
  );
}
