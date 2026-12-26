import { useState } from 'react';
import { Alert, Button, Input, Modal, Space, Table, Upload, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../../api';
import type { EvalCase } from '../../api/types';

interface CaseImportModalProps {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

/** 后端 POST /api/eval/cases/import 返回体 */
interface ImportResult {
  imported: number;
  skipped: number;
  errors: unknown[];
  total: number;
}

const str = (v: unknown): string | undefined =>
  typeof v === 'string' && v.trim().length > 0 ? v : undefined;

const toPriority = (v: string | undefined): EvalCase['priority'] =>
  v === 'P0' || v === 'P1' || v === 'P2' ? v : undefined;

const toDifficulty = (v: string | undefined): EvalCase['difficulty'] =>
  v === 'easy' || v === 'medium' || v === 'hard' ? v : undefined;

const toStatus = (v: string | undefined): EvalCase['status'] =>
  v === 'active' || v === 'deprecated' ? v : undefined;

const toSource = (v: string | undefined): EvalCase['source'] =>
  v === 'manual' || v === 'chat' ? v : undefined;

/** enabled 允许数字 1/0 或布尔 */
function toEnabled(v: unknown): number | undefined {
  if (typeof v === 'number') return v;
  if (v === true) return 1;
  if (v === false) return 0;
  return undefined;
}

/** 单条原始记录 → Partial<EvalCase>，question 必填 */
function toCase(raw: Record<string, unknown>, index: number): Partial<EvalCase> {
  const question = str(raw.question);
  if (!question) throw new Error(`第 ${index + 1} 条缺少 question 字段`);
  return {
    question,
    groupName: str(raw.groupName),
    category: str(raw.category),
    priority: toPriority(str(raw.priority)),
    expectedAnswer: str(raw.expectedAnswer),
    expectedDocs: str(raw.expectedDocs),
    precondition: str(raw.precondition),
    acceptanceCriteria: str(raw.acceptanceCriteria),
    owner: str(raw.owner),
    tags: str(raw.tags),
    difficulty: toDifficulty(str(raw.difficulty)),
    testType: str(raw.testType),
    version: str(raw.version),
    status: toStatus(str(raw.status)),
    enabled: toEnabled(raw.enabled),
    source: toSource(str(raw.source)),
  };
}

/** JSON 文本 → Partial<EvalCase>[]；失败抛带位置信息的错误 */
function parseCases(text: string): Partial<EvalCase>[] {
  const data: unknown = JSON.parse(text);
  if (!Array.isArray(data)) throw new Error('JSON 顶层必须是数组');
  return data.map((item, index) => {
    if (typeof item !== 'object' || item === null || Array.isArray(item)) {
      throw new Error(`第 ${index + 1} 条不是对象`);
    }
    return toCase(item as Record<string, unknown>, index);
  });
}

/** 返回体收窄，避免依赖后端字段缺失时的 undefined */
function toImportResult(raw: unknown): ImportResult {
  const obj: Record<string, unknown> =
    typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>) : {};
  const num = (v: unknown): number => (typeof v === 'number' ? v : 0);
  return {
    imported: num(obj.imported),
    skipped: num(obj.skipped),
    errors: Array.isArray(obj.errors) ? obj.errors : [],
    total: num(obj.total),
  };
}

const errorText = (e: unknown): string =>
  typeof e === 'string' ? e : JSON.stringify(e);

export default function CaseImportModal({ open, onClose, onImported }: CaseImportModalProps) {
  const [text, setText] = useState('');
  const [parsed, setParsed] = useState<Partial<EvalCase>[] | null>(null);
  const [importing, setImporting] = useState(false);

  const handleParse = () => {
    try {
      const cases = parseCases(text);
      setParsed(cases);
      message.success(`解析成功，共 ${cases.length} 条`);
    } catch (err) {
      setParsed(null);
      message.error(`解析失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleFile = (file: File): boolean => {
    const reader = new FileReader();
    reader.onload = () => {
      const content = typeof reader.result === 'string' ? reader.result : '';
      setText(content);
      setParsed(null);
      message.success(`已读取文件 ${file.name}`);
    };
    reader.onerror = () => message.error('文件读取失败，请重试');
    reader.readAsText(file);
    return false;
  };

  const handleImport = async () => {
    const cases = parsed;
    if (!cases || cases.length === 0) return;
    setImporting(true);
    try {
      const raw: unknown = await evalApi.importCases(cases);
      const result = toImportResult(raw);
      message.success(`导入 ${result.imported} 条，跳过 ${result.skipped} 条`);
      if (result.errors.length > 0) {
        Modal.warning({
          title: `部分用例导入失败（${result.errors.length} 条）`,
          content: (
            <ul style={{ maxHeight: 260, overflow: 'auto' }}>
              {result.errors.slice(0, 10).map((e, i) => (
                <li key={i}>{errorText(e)}</li>
              ))}
            </ul>
          ),
        });
      }
      setText('');
      setParsed(null);
      onImported();
      onClose();
    } catch (err) {
      message.error(`导入失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setImporting(false);
    }
  };

  const columns: ColumnsType<Partial<EvalCase>> = [
    { title: '问题', dataIndex: 'question', ellipsis: true },
    { title: '分组', dataIndex: 'groupName', width: 160 },
    { title: '优先级', dataIndex: 'priority', width: 90 },
  ];

  return (
    <Modal
      open={open}
      title="批量导入评测用例"
      width={760}
      destroyOnClose
      onCancel={onClose}
      footer={
        <Space>
          <Button onClick={onClose} disabled={importing}>
            取消
          </Button>
          <Button onClick={handleParse} disabled={importing || text.trim().length === 0}>
            解析预览
          </Button>
          <Button
            type="primary"
            loading={importing}
            disabled={!parsed || parsed.length === 0}
            onClick={handleImport}
          >
            开始导入
          </Button>
        </Space>
      }
    >
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Alert
          type="info"
          showIcon
          message="支持粘贴 JSON 数组或上传 .json 文件"
          description={
            <span>
              每条至少包含 <code>question</code>，可选{' '}
              <code>
                groupName/category/priority/expectedAnswer/expectedDocs/precondition/acceptanceCriteria/owner/tags/difficulty/testType/version/status/enabled/source
              </code>
              。
            </span>
          }
        />

        <Input.TextArea
          rows={12}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setParsed(null);
          }}
          placeholder='[{"question": "...", "groupName": "默认分组", "priority": "P1"}]'
        />

        <Space wrap>
          <Upload accept=".json,application/json" showUploadList={false} beforeUpload={handleFile}>
            <Button>选择 .json 文件</Button>
          </Upload>
          <span style={{ color: '#8c8c8c' }}>
            {parsed ? `已解析 ${parsed.length} 条` : '尚未解析'}
          </span>
        </Space>

        {parsed && parsed.length > 0 && (
          <Table
            rowKey={(r, index) => `${r.question}-${index ?? 0}`}
            size="small"
            columns={columns}
            dataSource={parsed.slice(0, 5)}
            pagination={false}
            locale={{ emptyText: '无数据' }}
          />
        )}
      </Space>
    </Modal>
  );
}
