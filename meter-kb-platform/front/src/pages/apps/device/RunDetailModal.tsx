import { useEffect, useState } from 'react';
import { Alert, Button, Descriptions, Modal, Space, Table, message } from 'antd';
import { CloudUploadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../../api/device';
import type { DeviceStepResult, DeviceTestRun } from '../../../api/device';
import { saasApi } from '../../../api/saas';
import { StatusTag } from '../../../components/ui';
import { fmtTime } from './common';
import { runStatusMeta } from './testPlanMeta';
import styles from './TestPlanTab.module.css';

const stepColumns: ColumnsType<DeviceStepResult> = [
  {
    title: '步骤',
    key: 'step',
    width: 170,
    render: (_, r) => `#${r.stepIndex + 1} ${r.stepName}`,
  },
  {
    title: '请求 hex',
    dataIndex: 'requestHex',
    width: 190,
    ellipsis: true,
    render: (v?: string) => <span className="mono">{v || '—'}</span>,
  },
  {
    title: '响应 hex',
    dataIndex: 'responseHex',
    width: 190,
    ellipsis: true,
    render: (v?: string) => <span className="mono">{v || '—'}</span>,
  },
  {
    title: '耗时',
    dataIndex: 'latencyMs',
    width: 90,
    render: (v?: number) => (v === undefined ? '—' : `${v} ms`),
  },
  {
    title: '结果',
    dataIndex: 'passed',
    width: 90,
    render: (v?: number) =>
      v === 1 ? (
        <StatusTag tone="success">通过</StatusTag>
      ) : v === 0 ? (
        <StatusTag tone="error">失败</StatusTag>
      ) : (
        '—'
      ),
  },
  {
    title: '消息',
    dataIndex: 'message',
    render: (v?: string) => v || '—',
  },
];

interface RunDetailModalProps {
  /** 打开弹窗的批次（含基础信息，步骤按需拉取） */
  run: DeviceTestRun | null;
  onClose: () => void;
}

/** 运行批次详情弹窗：批次概览 + 步骤结果，运行中自动轮询，可推送报告到 SaaS */
export default function RunDetailModal({ run, onClose }: RunDetailModalProps) {
  const [detail, setDetail] = useState<DeviceTestRun | null>(run);
  const [steps, setSteps] = useState<DeviceStepResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [pushing, setPushing] = useState(false);

  const runId = run?.id;
  const detailStatus = detail?.status;

  // 打开时拉取步骤结果
  useEffect(() => {
    if (!run) return;
    setDetail(run);
    setSteps([]);
    setLoading(true);
    deviceApi
      .runSteps(run.id)
      .then(setSteps)
      .catch(() => undefined)
      .finally(() => setLoading(false));
  }, [run]);

  // 批次运行中时每 1.5 秒刷新 run 与步骤
  useEffect(() => {
    if (!runId || detailStatus !== 'RUNNING') return;
    const timer = setInterval(() => {
      Promise.all([deviceApi.run(runId), deviceApi.runSteps(runId)])
        .then(([r, stepList]) => {
          setDetail(r);
          setSteps(stepList);
        })
        .catch(() => undefined);
    }, 1500);
    return () => clearInterval(timer);
  }, [runId, detailStatus]);

  /** 把当前批次的测试报告推送到全部已启用的 SaaS 渠道 */
  const handlePushReport = async () => {
    if (!detail) return;
    setPushing(true);
    try {
      const res = await saasApi.pushDeviceReport(detail.id);
      if (res.targetCount === 0) {
        message.warning('尚未接入任何启用的 SaaS 渠道，请先在「SaaS 集成」中接入');
      } else if (res.successCount === res.targetCount) {
        message.success(`测试报告已推送至 ${res.successCount} 个渠道`);
      } else {
        message.warning(`报告推送完成：成功 ${res.successCount} / ${res.targetCount}`);
      }
    } catch {
      /* 提示已统一 */
    } finally {
      setPushing(false);
    }
  };

  const meta = detail ? runStatusMeta(detail.status) : null;

  return (
    <Modal
      open={!!run}
      title={detail ? `运行批次 #${detail.id} · ${detail.planName ?? ''}` : '运行批次'}
      width={960}
      onCancel={onClose}
      footer={
        detail ? (
          <Space wrap>
            <Button icon={<CloudUploadOutlined />} loading={pushing} onClick={handlePushReport}>
              推送报告到 SaaS
            </Button>
            <Button onClick={onClose}>关闭</Button>
          </Space>
        ) : null
      }
    >
      {detail && meta ? (
        <Space direction="vertical" size={16} className={styles.fullWidth}>
          <Alert
            type="info"
            showIcon
            message="测试报告可一键投递到飞书 / 企业微信 / 钉钉等已启用渠道，便于项目协同与客户汇报。"
          />
          <Descriptions column={4} size="small" bordered>
            <Descriptions.Item label="状态">
              <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
            </Descriptions.Item>
            <Descriptions.Item label="进度">
              {detail.passed}/{detail.total}
            </Descriptions.Item>
            <Descriptions.Item label="失败数">{detail.failed}</Descriptions.Item>
            <Descriptions.Item label="开始">{fmtTime(detail.startedAt)}</Descriptions.Item>
            <Descriptions.Item label="结束" span={2}>
              {fmtTime(detail.endedAt)}
            </Descriptions.Item>
            <Descriptions.Item label="错误信息" span={2}>
              {detail.errorMsg || '—'}
            </Descriptions.Item>
          </Descriptions>
          <Table<DeviceStepResult>
            rowKey="id"
            size="small"
            loading={loading}
            columns={stepColumns}
            dataSource={steps}
            pagination={false}
            locale={{ emptyText: '暂无步骤结果' }}
          />
        </Space>
      ) : null}
    </Modal>
  );
}
