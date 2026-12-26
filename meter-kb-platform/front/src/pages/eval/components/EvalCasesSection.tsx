import { useCallback, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Alert, Button, Form, Input, Modal, Popconfirm, Select, Space, Switch, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, UploadOutlined } from '@ant-design/icons';
import { evalApi } from '../../../api';
import type { EvalCase, EvalCaseStats, EvalGroupPreset } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatCard, StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import CaseImportModal from '../../../components/eval/CaseImportModal';
import CaseDetailDrawer from '../../../components/eval/CaseDetailDrawer';
import styles from './EvalCasesSection.module.css';

interface CaseForm {
  groupName: string;
  caseCode?: string;
  category?: string;
  priority?: 'P0' | 'P1' | 'P2';
  question: string;
  expectedAnswer?: string;
  expectedDocs?: string;
  enabled: boolean;
}

const CATEGORY_OPTIONS = ['功能', '性能', '安全', '边界', '回归', '合规'].map((c) => ({
  label: c,
  value: c,
}));

const PRIORITY_OPTIONS = ['P0', 'P1', 'P2'].map((p) => ({ label: p, value: p }));

/** 优先级 → 语义色 */
const PRIORITY_TONE: Record<string, StatusTone> = { P0: 'error', P1: 'warning', P2: 'info' };

/** 优先级标签 */
function priorityTag(v?: string): ReactNode {
  if (!v) return '-';
  return <StatusTag tone={PRIORITY_TONE[v] ?? 'neutral'}>{v}</StatusTag>;
}

/** 用例状态标签 */
function statusTag(v?: string): ReactNode {
  if (v === 'active') return <StatusTag tone="success">启用</StatusTag>;
  if (v === 'deprecated') return <StatusTag tone="neutral">停用</StatusTag>;
  return '-';
}

/** 评测用例管理（仅 ADMIN）：维护「问题 + 预期答案 + 期望召回文档」 */
export default function EvalCasesSection() {
  const [records, setRecords] = useState<EvalCase[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [loading, setLoading] = useState(false);
  const [group, setGroup] = useState<string | undefined>();
  const [source, setSource] = useState<string | undefined>();
  const [category, setCategory] = useState<string | undefined>();
  const [priority, setPriority] = useState<'P0' | 'P1' | 'P2' | undefined>();
  const [keyword, setKeyword] = useState('');
  const [groups, setGroups] = useState<string[]>([]);
  const [presets, setPresets] = useState<EvalGroupPreset[]>([]);
  const [stats, setStats] = useState<EvalCaseStats | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<EvalCase | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [detailRecord, setDetailRecord] = useState<EvalCase | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [form] = Form.useForm<CaseForm>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      // 列表与统计并行加载；统计失败不影响列表展示
      const [data, statData] = await Promise.all([
        evalApi.cases({
          group,
          source,
          category,
          priority,
          keyword: keyword || undefined,
          page,
          size,
        }),
        evalApi.caseStats().catch(() => null),
      ]);
      setRecords(data.records);
      setTotal(data.total);
      setStats(statData);
    } finally {
      setLoading(false);
    }
  }, [group, source, category, priority, keyword, page, size]);

  const loadGroups = useCallback(async () => {
    try {
      setGroups(await evalApi.groups());
    } catch {
      /* 忽略分组加载失败 */
    }
  }, []);

  const loadPresets = useCallback(async () => {
    try {
      setPresets(await evalApi.groupPresets());
    } catch {
      /* 忽略预设加载失败 */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void loadGroups();
    void loadPresets();
  }, [loadGroups, loadPresets]);

  const openCreate = () => {
    setEditing(null);
    form.setFieldsValue({
      groupName: group ?? '通用',
      caseCode: '',
      category: undefined,
      priority: undefined,
      question: '',
      expectedAnswer: '',
      expectedDocs: '',
      enabled: true,
    });
    setModalOpen(true);
  };

  const openEdit = (record: EvalCase) => {
    setEditing(record);
    form.setFieldsValue({
      groupName: record.groupName,
      caseCode: record.caseCode ?? '',
      category: record.category,
      priority: record.priority,
      question: record.question,
      expectedAnswer: record.expectedAnswer ?? '',
      expectedDocs: record.expectedDocs ?? '',
      enabled: record.enabled === 1,
    });
    setModalOpen(true);
  };

  const handleSave = async () => {
    const values = await form.validateFields();
    const payload: Partial<EvalCase> = {
      groupName: values.groupName,
      caseCode: values.caseCode || undefined,
      category: values.category || undefined,
      priority: values.priority,
      question: values.question,
      expectedAnswer: values.expectedAnswer,
      expectedDocs: values.expectedDocs,
      // 后端存 1/0，表单用布尔开关
      enabled: values.enabled ? 1 : 0,
    };
    if (editing) {
      await evalApi.updateCase(editing.id, payload);
      message.success('已更新用例');
    } else {
      // 人工录入的用例标记来源，便于与对话沉淀的用例区分
      await evalApi.createCase({ ...payload, source: 'manual' });
      message.success('已新增用例');
    }
    setModalOpen(false);
    void load();
    void loadPresets();
  };

  const handleDelete = async (id: number) => {
    await evalApi.deleteCase(id);
    message.success('已删除用例');
    void load();
    void loadPresets();
  };

  const handleImported = () => {
    setImportOpen(false);
    void load();
    void loadPresets();
  };

  const priorityCount = (name: string): number | '-' =>
    stats ? (stats.byPriority.find((p) => p.name === name)?.count ?? 0) : '-';

  const columns: ColumnsType<EvalCase> = [
    { title: '用例编号', dataIndex: 'caseCode', width: 120, render: (v?: string) => v ?? '-' },
    {
      title: '分组',
      dataIndex: 'groupName',
      width: 110,
      render: (v: string) => <StatusTag tone="info">{v}</StatusTag>,
    },
    { title: '分类', dataIndex: 'category', width: 90, render: (v?: string) => v ?? '-' },
    { title: '优先级', dataIndex: 'priority', width: 90, render: (v?: string) => priorityTag(v) },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    { title: '预期答案', dataIndex: 'expectedAnswer', ellipsis: true, width: 240 },
    { title: '期望召回文档', dataIndex: 'expectedDocs', ellipsis: true, width: 200 },
    { title: '负责人', dataIndex: 'owner', width: 100, render: (v?: string) => v || '-' },
    { title: '状态', dataIndex: 'status', width: 90, render: (v?: string) => statusTag(v) },
    {
      title: '操作',
      width: 200,
      render: (_, record) => (
        <Space>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setDetailRecord(record);
              setDetailOpen(true);
            }}
          >
            详情
          </Button>
          <Button type="link" size="small" onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该用例？" onConfirm={() => handleDelete(record.id)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  /** 移动端用例卡片 */
  const renderCaseCard = (record: EvalCase): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.question}</div>
        {priorityTag(record.priority)}
      </div>
      <div className={styles.cardMeta}>
        {record.caseCode || '-'} · {record.groupName}
        {record.category ? ` · ${record.category}` : ''}
      </div>
      {record.expectedAnswer ? (
        <div className={styles.cardField}>
          <div className={styles.fieldLabel}>预期答案</div>
          <div className={styles.fieldValue}>{record.expectedAnswer}</div>
        </div>
      ) : null}
      {record.expectedDocs ? (
        <div className={styles.cardField}>
          <div className={styles.fieldLabel}>期望召回文档</div>
          <div className={styles.fieldValue}>{record.expectedDocs}</div>
        </div>
      ) : null}
      <div className={styles.cardMeta}>状态：{record.status === 'active' ? '启用' : '停用'}</div>
    </>
  );

  return (
    <div className={styles.section}>
      <SectionCard
        title="评测用例集"
        description="维护「问题 + 预期答案 + 期望召回文档」，评测时按此回归"
        extra={
          <Space wrap>
            <Button icon={<UploadOutlined />} onClick={() => setImportOpen(true)}>
              批量导入
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新增用例
            </Button>
          </Space>
        }
      >
        <div className={styles.statGrid}>
          <StatCard label="总用例数" value={stats ? stats.total : '-'} />
          <StatCard label="P0 用例" value={priorityCount('P0')} />
          <StatCard label="P1 用例" value={priorityCount('P1')} />
          <StatCard label="P2 用例" value={priorityCount('P2')} />
          <StatCard label="分组数" value={stats ? stats.byGroup.length : '-'} />
        </div>

        <Alert
          className={styles.alertGap}
          type="info"
          showIcon
          message="用例分组怎么用？"
          description={
            <Space direction="vertical" size={4} className={styles.fullWidth}>
              <span className={styles.metaText}>
                分组 = 业务场景。评测时按分组执行，可定位「哪一类问题退化了」；分组通过率会进入质量仪表盘。点击下方分组可直接筛选用例。
              </span>
              <Space wrap size={[8, 8]}>
                {groups.map((g) => (
                  <button
                    type="button"
                    key={g}
                    className={styles.groupChip}
                    title={presets.find((p) => p.name === g)?.description || '按分组筛选用例'}
                    onClick={() => {
                      setGroup(g);
                      setPage(1);
                    }}
                  >
                    {g}
                  </button>
                ))}
              </Space>
            </Space>
          }
        />

        <div className={styles.filterRow}>
          <Select
            className={styles.filterSelect}
            placeholder="全部分组"
            allowClear
            value={group}
            onChange={(v) => {
              setGroup(v);
              setPage(1);
            }}
            options={groups.map((g) => ({ label: g, value: g }))}
          />
          <Select
            className={styles.filterSelect}
            placeholder="全部来源"
            allowClear
            value={source}
            onChange={(v) => {
              setSource(v);
              setPage(1);
            }}
            options={[
              { label: '人工录入', value: 'manual' },
              { label: '对话沉淀', value: 'chat' },
            ]}
          />
          <Select
            className={styles.filterSelect}
            placeholder="全部分类"
            allowClear
            value={category}
            onChange={(v) => {
              setCategory(v);
              setPage(1);
            }}
            options={CATEGORY_OPTIONS}
          />
          <Select
            className={styles.filterSelect}
            placeholder="全部优先级"
            allowClear
            value={priority}
            onChange={(v) => {
              setPriority(v);
              setPage(1);
            }}
            options={PRIORITY_OPTIONS}
          />
          <Input.Search
            className={styles.filterSearch}
            placeholder="搜索问题关键词"
            allowClear
            onSearch={(v) => {
              setKeyword(v);
              setPage(1);
            }}
          />
        </div>

        <DataTable<EvalCase>
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={records}
          pagination={{
            current: page,
            pageSize: size,
            total,
            showSizeChanger: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, s) => {
              setPage(p);
              setSize(s);
            },
          }}
          emptyText={<EmptyState title="暂无评测用例" description="点击「新增用例」或「批量导入」创建" />}
          mobileTitle={(r) => r.question}
          renderMobileCard={renderCaseCard}
          mobileActions={(record) => (
            <Space>
              <Button size="small" onClick={() => { setDetailRecord(record); setDetailOpen(true); }}>
                详情
              </Button>
              <Button size="small" onClick={() => openEdit(record)}>
                编辑
              </Button>
              <Popconfirm title="确认删除该用例？" onConfirm={() => handleDelete(record.id)}>
                <Button size="small" danger>
                  删除
                </Button>
              </Popconfirm>
            </Space>
          )}
        />
      </SectionCard>

      <Modal
        title={editing ? '编辑用例' : '新增用例'}
        open={modalOpen}
        onOk={() => void handleSave()}
        onCancel={() => setModalOpen(false)}
        okText="保存"
        destroyOnHidden
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Form.Item name="groupName" label="业务分组">
            <Select
              placeholder="选择或输入分组"
              options={groups.map((g) => ({ label: g, value: g }))}
              mode="tags"
              maxCount={1}
            />
          </Form.Item>
          <Form.Item name="caseCode" label="用例编号">
            <Input placeholder="如：EC-FUNC-001，留空由系统生成" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Select placeholder="选择分类" allowClear options={CATEGORY_OPTIONS} />
          </Form.Item>
          <Form.Item name="priority" label="优先级">
            <Select placeholder="选择优先级" allowClear options={PRIORITY_OPTIONS} />
          </Form.Item>
          <Form.Item name="question" label="问题" rules={[{ required: true, message: '请填写问题' }]}>
            <Input.TextArea rows={3} placeholder="如：DL/T 645 通信超时如何排查？" />
          </Form.Item>
          <Form.Item name="expectedAnswer" label="预期标准答案（用于 BLEU / ROUGE）">
            <Input.TextArea rows={4} placeholder="参考答案，留空则不算文本相似度指标" />
          </Form.Item>
          <Form.Item
            name="expectedDocs"
            label="期望召回文档（用于 Recall@k / MRR）"
            extra="多个文件名用逗号分隔，如：DL-T645协议.docx, 电表检定规程.pdf"
          >
            <Input placeholder="文件名，逗号分隔" />
          </Form.Item>
          <Form.Item name="enabled" label="参与评测" valuePropName="checked">
            <Switch checkedChildren="启用" unCheckedChildren="停用" />
          </Form.Item>
        </Form>
      </Modal>

      <CaseImportModal open={importOpen} onClose={() => setImportOpen(false)} onImported={handleImported} />

      <CaseDetailDrawer record={detailRecord} open={detailOpen} onClose={() => setDetailOpen(false)} />
    </div>
  );
}
