import { useState } from 'react';
import { Button, Popconfirm, Space, Tooltip, message } from 'antd';
import {
  DeleteOutlined,
  EditOutlined,
  PlayCircleOutlined,
  RobotOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../../api/device';
import type { DeviceChannel, DeviceProtocol, DeviceTestPlan } from '../../../api/device';
import { DataTable, EmptyState, SectionCard } from '../../../components/ui';
import { fmtTime } from './common';
import PlanFormModal from './PlanFormModal';

interface PlanPaneProps {
  plans: DeviceTestPlan[];
  protocols: DeviceProtocol[];
  channels: DeviceChannel[];
  loading: boolean;
  onReload: () => void;
  /** 选中方案并跳转到「执行与运行记录」 */
  onRunPlan: (plan: DeviceTestPlan) => void;
}

/** 测试方案面板：方案列表、AI 生成、编辑与删除 */
export default function PlanPane({
  plans,
  protocols,
  channels,
  loading,
  onReload,
  onRunPlan,
}: PlanPaneProps) {
  const [modal, setModal] = useState<{ open: boolean; mode: 'ai' | 'edit'; plan?: DeviceTestPlan }>({
    open: false,
    mode: 'edit',
  });

  const openAiPlan = (plan?: DeviceTestPlan) => setModal({ open: true, mode: 'ai', plan });
  const openEditPlan = (plan: DeviceTestPlan) => setModal({ open: true, mode: 'edit', plan });

  const handleDeletePlan = async (id: number) => {
    await deviceApi.deletePlan(id);
    message.success('方案已删除');
    onReload();
  };

  const columns: ColumnsType<DeviceTestPlan> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '协议',
      key: 'protocol',
      width: 150,
      ellipsis: true,
      render: (_, r) =>
        r.protocolId === undefined
          ? '—'
          : protocols.find((p) => p.id === r.protocolId)?.name ?? `#${r.protocolId}`,
    },
    {
      title: '通道',
      key: 'channel',
      width: 150,
      ellipsis: true,
      render: (_, r) =>
        r.channelId === undefined
          ? '—'
          : channels.find((c) => c.id === r.channelId)?.name ?? `#${r.channelId}`,
    },
    { title: '步骤数', dataIndex: 'stepCount', width: 90, render: (v: number) => v ?? 0 },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      width: 180,
      render: (v?: string) => fmtTime(v),
    },
    {
      title: '操作',
      key: 'actions',
      width: 170,
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title={r.protocolId ? 'AI 生成方案' : '该方案未关联协议，无法 AI 生成'}>
            <span>
              <Button
                type="text"
                size="small"
                icon={<RobotOutlined />}
                disabled={!r.protocolId}
                aria-label="AI 生成方案"
                onClick={() => openAiPlan(r)}
              />
            </span>
          </Tooltip>
          <Tooltip title="编辑方案">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="编辑方案"
              onClick={() => openEditPlan(r)}
            />
          </Tooltip>
          <Tooltip title="选中并前往执行">
            <Button
              type="text"
              size="small"
              icon={<PlayCircleOutlined />}
              aria-label="执行方案"
              onClick={() => onRunPlan(r)}
            />
          </Tooltip>
          <Popconfirm title="确定删除该方案？" onConfirm={() => handleDeletePlan(r.id)}>
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              aria-label="删除方案"
            />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const mobileActions = (r: DeviceTestPlan) => (
    <Space size={4} wrap>
      <Button size="small" icon={<PlayCircleOutlined />} onClick={() => onRunPlan(r)}>
        执行
      </Button>
      <Button size="small" icon={<EditOutlined />} onClick={() => openEditPlan(r)}>
        编辑
      </Button>
      <Button
        size="small"
        icon={<RobotOutlined />}
        disabled={!r.protocolId}
        onClick={() => openAiPlan(r)}
      >
        AI
      </Button>
      <Popconfirm title="确定删除该方案？" onConfirm={() => handleDeletePlan(r.id)}>
        <Button size="small" danger icon={<DeleteOutlined />}>
          删除
        </Button>
      </Popconfirm>
    </Space>
  );

  return (
    <SectionCard
      title="测试方案"
      description="测试方案 = 一组按顺序执行的报文步骤，可先 AI 生成再手动微调"
      extra={
        plans.length > 0 ? (
          <Button icon={<RobotOutlined />} onClick={() => openAiPlan()}>
            AI 生成方案
          </Button>
        ) : null
      }
      flush
    >
      {plans.length === 0 && !loading ? (
        <EmptyState
          title="暂无测试方案"
          description="可以先 AI 生成，再手动微调。"
          action={
            <Button type="primary" icon={<RobotOutlined />} onClick={() => openAiPlan()}>
              AI 生成测试方案
            </Button>
          }
        />
      ) : (
        <DataTable<DeviceTestPlan>
          rowKey="id"
          size="small"
          loading={loading}
          columns={columns}
          dataSource={plans}
          pagination={{ pageSize: 6, showTotal: (t) => `共 ${t} 条` }}
          mobileActions={mobileActions}
        />
      )}

      <PlanFormModal
        open={modal.open}
        mode={modal.mode}
        plan={modal.plan}
        protocols={protocols}
        channels={channels}
        onClose={() => setModal((s) => ({ ...s, open: false }))}
        onSaved={onReload}
      />
    </SectionCard>
  );
}
