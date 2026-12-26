import { useEffect, useState } from 'react';
import { Button, Form, Input, InputNumber, Popconfirm, Space, message } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import { useIsMobile } from '../../../theme/responsive';
import { csApi } from '../../../api';
import type { CsQcRecord, CsQcRule } from '../../../api/types';
import QcRuleModal from './QcRuleModal';
import type { QcRuleForm } from './QcRuleModal';
import styles from './csPanels.module.css';

interface ScanForm {
  conversationId: number;
  messageId?: number;
  content: string;
}

const QC_STATUS_TONE: Record<string, StatusTone> = {
  PENDING: 'warning',
  CONFIRMED: 'error',
  IGNORED: 'neutral',
};

/** 质检：规则管理（新建 / 编辑 / 删除）+ 消息扫描 + 质检记录复核 */
export default function QcPanel() {
  const isMobile = useIsMobile();

  // ---------- 质检规则 ----------
  const [rules, setRules] = useState<CsQcRule[]>([]);
  const [rulesTotal, setRulesTotal] = useState(0);
  const [rulesPage, setRulesPage] = useState(1);
  const [rulesLoading, setRulesLoading] = useState(false);
  const [ruleModal, setRuleModal] = useState(false);
  const [ruleSubmitting, setRuleSubmitting] = useState(false);
  const [editingRule, setEditingRule] = useState<CsQcRule | null>(null);
  const [ruleForm] = Form.useForm<QcRuleForm>();

  const loadRules = async (p = 1) => {
    setRulesLoading(true);
    try {
      const data = await csApi.qcRules({ page: p, size: 10 });
      setRules(data.records);
      setRulesTotal(data.total);
      setRulesPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRulesLoading(false);
    }
  };

  useEffect(() => {
    loadRules(1);
  }, []);

  const openCreateRule = () => {
    setEditingRule(null);
    ruleForm.resetFields();
    ruleForm.setFieldsValue({ enabled: 1 });
    setRuleModal(true);
  };

  const openEditRule = (r: CsQcRule) => {
    setEditingRule(r);
    ruleForm.setFieldsValue({
      name: r.name,
      ruleType: r.ruleType,
      keywords: r.keywords,
      score: r.score,
      enabled: r.enabled,
    });
    setRuleModal(true);
  };

  const submitRule = async () => {
    const values = await ruleForm.validateFields();
    setRuleSubmitting(true);
    try {
      if (editingRule) {
        await csApi.updateQcRule(editingRule.id, values);
        message.success('已更新规则');
      } else {
        await csApi.createQcRule(values);
        message.success('已创建规则');
      }
      setRuleModal(false);
      loadRules(rulesPage);
    } catch {
      // 校验或请求失败
    } finally {
      setRuleSubmitting(false);
    }
  };

  const removeRule = async (id: number) => {
    try {
      await csApi.removeQcRule(id);
      message.success('已删除规则');
      loadRules(rulesPage);
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- 消息扫描 / 质检记录 ----------
  const [scanForm] = Form.useForm<ScanForm>();
  const [records, setRecords] = useState<CsQcRecord[]>([]);
  const [recordsTotal, setRecordsTotal] = useState(0);
  const [recordsPage, setRecordsPage] = useState(1);
  const [recordsLoading, setRecordsLoading] = useState(false);

  const loadRecords = async (p = 1, convId?: number) => {
    setRecordsLoading(true);
    try {
      const data = await csApi.qcRecords({ page: p, size: 10, conversationId: convId });
      setRecords(data.records);
      setRecordsTotal(data.total);
      setRecordsPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRecordsLoading(false);
    }
  };

  useEffect(() => {
    loadRecords(1);
  }, []);

  const submitScan = async () => {
    const values = await scanForm.validateFields();
    try {
      await csApi.scanMessage({
        conversationId: values.conversationId,
        messageId: values.messageId,
        content: values.content,
      });
      message.success('扫描完成');
      loadRecords(1, values.conversationId);
    } catch {
      // 拦截器已提示
    }
  };

  const reviewRecord = async (id: number, status: 'CONFIRMED' | 'IGNORED') => {
    try {
      await csApi.reviewQcRecord(id, status);
      message.success(status === 'CONFIRMED' ? '已确认' : '已忽略');
      loadRecords(recordsPage);
    } catch {
      // 拦截器已提示
    }
  };

  const ruleColumns: ColumnsType<CsQcRule> = [
    { title: '名称', dataIndex: 'name', key: 'name' },
    { title: '类型', dataIndex: 'ruleType', key: 'ruleType', width: 110 },
    { title: '关键词', dataIndex: 'keywords', key: 'keywords', ellipsis: true },
    { title: '扣分', dataIndex: 'score', key: 'score', width: 80 },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 80,
      render: (e?: number) => (
        <StatusTag tone={e ? 'success' : 'neutral'}>{e ? '启用' : '停用'}</StatusTag>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_: unknown, r: CsQcRule) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEditRule(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该规则？" onConfirm={() => removeRule(r.id)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const recordColumns: ColumnsType<CsQcRecord> = [
    { title: '会话ID', dataIndex: 'conversationId', key: 'conversationId', width: 100 },
    { title: '消息ID', dataIndex: 'messageId', key: 'messageId', width: 90 },
    { title: '命中规则', dataIndex: 'ruleName', key: 'ruleName', ellipsis: true },
    { title: '命中内容', dataIndex: 'hitContent', key: 'hitContent', ellipsis: true },
    { title: '扣分', dataIndex: 'deductScore', key: 'deductScore', width: 80 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s?: string) => (
        <StatusTag tone={QC_STATUS_TONE[s ?? ''] ?? 'neutral'}>{s ?? '-'}</StatusTag>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_: unknown, r: CsQcRecord) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => reviewRecord(r.id, 'CONFIRMED')}>
            确认
          </Button>
          <Button type="link" size="small" onClick={() => reviewRecord(r.id, 'IGNORED')}>
            忽略
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div className={styles.stack}>
      <SectionCard
        title="质检规则"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={openCreateRule}
            className={styles.touchBtn}
          >
            新建规则
          </Button>
        }
        flush
      >
        <DataTable<CsQcRule>
          rowKey="id"
          loading={rulesLoading}
          columns={ruleColumns}
          dataSource={rules}
          pagination={{
            current: rulesPage,
            pageSize: 10,
            total: rulesTotal,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p) => loadRules(p),
          }}
          emptyText={<EmptyState title="暂无规则" />}
          renderMobileCard={(r) => (
            <div className={styles.mCard}>
              <div className={styles.mCardHead}>
                <span className={styles.mCardTitle}>{r.name}</span>
                <StatusTag tone={r.enabled ? 'success' : 'neutral'}>
                  {r.enabled ? '启用' : '停用'}
                </StatusTag>
              </div>
              <div className={styles.mCardMeta}>
                类型：{r.ruleType ?? '-'} · 扣分：{r.score ?? '-'}
              </div>
              {r.keywords ? <div className={styles.mCardMeta}>关键词：{r.keywords}</div> : null}
            </div>
          )}
          mobileActions={(r) => (
            <Space size={8} wrap>
              <Button
                size="small"
                className={styles.touchBtn}
                onClick={() => openEditRule(r)}
              >
                编辑
              </Button>
              <Popconfirm title="确认删除该规则？" onConfirm={() => removeRule(r.id)}>
                <Button size="small" danger className={styles.touchBtn}>
                  删除
                </Button>
              </Popconfirm>
            </Space>
          )}
        />
      </SectionCard>

      <SectionCard title="消息扫描">
        <Form form={scanForm} layout={isMobile ? 'vertical' : 'inline'} className={styles.inlineForm}>
          <Form.Item
            name="conversationId"
            label="会话ID"
            rules={[{ required: true, message: '请输入会话ID' }]}
          >
            <InputNumber placeholder="会话ID" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item name="messageId" label="消息ID">
            <InputNumber placeholder="消息ID" className={styles.fieldSm} />
          </Form.Item>
          <Form.Item
            name="content"
            label="内容"
            rules={[{ required: true, message: '请输入内容' }]}
          >
            <Input placeholder="待扫描消息内容" className={styles.fieldMd} />
          </Form.Item>
          <Form.Item className={styles.formAction}>
            <Button type="primary" onClick={submitScan} className={styles.touchBtn}>
              扫描
            </Button>
          </Form.Item>
        </Form>
      </SectionCard>

      <SectionCard title="质检记录" flush>
        <DataTable<CsQcRecord>
          rowKey="id"
          loading={recordsLoading}
          columns={recordColumns}
          dataSource={records}
          pagination={{
            current: recordsPage,
            pageSize: 10,
            total: recordsTotal,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p) => loadRecords(p),
          }}
          emptyText={<EmptyState title="暂无质检记录" />}
          renderMobileCard={(r) => (
            <div className={styles.mCard}>
              <div className={styles.mCardHead}>
                <span className={styles.mCardTitle}>会话 #{r.conversationId}</span>
                <StatusTag tone={QC_STATUS_TONE[r.status ?? ''] ?? 'neutral'}>
                  {r.status ?? '-'}
                </StatusTag>
              </div>
              <div className={styles.mCardMeta}>
                命中规则：{r.ruleName ?? '-'} · 扣分：{r.deductScore ?? '-'}
              </div>
              {r.hitContent ? (
                <div className={styles.mCardMeta}>命中内容：{r.hitContent}</div>
              ) : null}
            </div>
          )}
          mobileActions={(r) => (
            <Space size={8} wrap>
              <Button
                type="primary"
                size="small"
                className={styles.touchBtn}
                onClick={() => reviewRecord(r.id, 'CONFIRMED')}
              >
                确认
              </Button>
              <Button
                size="small"
                className={styles.touchBtn}
                onClick={() => reviewRecord(r.id, 'IGNORED')}
              >
                忽略
              </Button>
            </Space>
          )}
        />
      </SectionCard>

      <QcRuleModal
        open={ruleModal}
        editing={editingRule}
        submitting={ruleSubmitting}
        form={ruleForm}
        onCancel={() => setRuleModal(false)}
        onOk={submitRule}
      />
    </div>
  );
}
