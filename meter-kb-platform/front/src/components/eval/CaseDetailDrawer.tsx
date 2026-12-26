import { Descriptions, Drawer, Empty, Tag, Typography } from 'antd';
import type { EvalCase } from '../../api/types';

interface CaseDetailDrawerProps {
  record: EvalCase | null;
  open: boolean;
  onClose: () => void;
}

/** 空值兜底 */
const fmt = (v?: string) => (v && v.trim() ? v : '—');

/** 优先级 Tag 颜色：P0 red / P1 orange / P2 blue */
const priorityColor = (p?: string) => {
  if (p === 'P0') return 'red';
  if (p === 'P1') return 'orange';
  if (p === 'P2') return 'blue';
  return 'default';
};

/** 难度文案 */
const difficultyText = (d?: string) => {
  if (d === 'easy') return '简单';
  if (d === 'medium') return '中等';
  if (d === 'hard') return '困难';
  return '—';
};

/** 用例状态：active=green / deprecated=default */
const statusTag = (s?: string) =>
  s === 'active' ? (
    <Tag color="green">生效</Tag>
  ) : s === 'deprecated' ? (
    <Tag>已废弃</Tag>
  ) : (
    <Tag>—</Tag>
  );

/** 来源文案 */
const sourceText = (s?: string) =>
  s === 'chat' ? '对话沉淀' : s === 'manual' ? '人工录入' : '—';

export default function CaseDetailDrawer({ record, open, onClose }: CaseDetailDrawerProps) {
  const renderBody = () => {
    if (!record) {
      return <Empty description="暂无用例数据" />;
    }
    return (
      <>
        <Descriptions column={2} bordered size="small">
          <Descriptions.Item label="用例编号">{fmt(record.caseCode)}</Descriptions.Item>
          <Descriptions.Item label="分组">
            <Tag color="blue">{fmt(record.groupName)}</Tag>
          </Descriptions.Item>
          <Descriptions.Item label="分类">{fmt(record.category)}</Descriptions.Item>
          <Descriptions.Item label="优先级">
            <Tag color={priorityColor(record.priority)}>{record.priority ?? '—'}</Tag>
          </Descriptions.Item>
          <Descriptions.Item label="难度">{difficultyText(record.difficulty)}</Descriptions.Item>
          <Descriptions.Item label="测试类型">{fmt(record.testType)}</Descriptions.Item>
          <Descriptions.Item label="版本">{fmt(record.version)}</Descriptions.Item>
          <Descriptions.Item label="状态">{statusTag(record.status)}</Descriptions.Item>
          <Descriptions.Item label="负责人">{fmt(record.owner)}</Descriptions.Item>
          <Descriptions.Item label="来源">{sourceText(record.source)}</Descriptions.Item>
          <Descriptions.Item label="参与评测">
            {record.enabled === 1 ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>}
          </Descriptions.Item>
          <Descriptions.Item label="创建时间">{fmt(record.createTime)}</Descriptions.Item>
        </Descriptions>

        <Typography.Paragraph style={{ marginTop: 16, marginBottom: 8 }} strong>
          问题
        </Typography.Paragraph>
        <Typography.Paragraph copyable>{record.question}</Typography.Paragraph>

        <Typography.Paragraph style={{ marginTop: 16, marginBottom: 8 }} strong>
          预期答案
        </Typography.Paragraph>
        <Typography.Paragraph copyable>{fmt(record.expectedAnswer)}</Typography.Paragraph>

        <Typography.Paragraph style={{ marginTop: 16, marginBottom: 8 }} strong>
          期望召回文档
        </Typography.Paragraph>
        <Typography.Paragraph copyable>{fmt(record.expectedDocs)}</Typography.Paragraph>

        <Typography.Paragraph style={{ marginTop: 16, marginBottom: 8 }} strong>
          前置条件
        </Typography.Paragraph>
        <Typography.Paragraph copyable>{fmt(record.precondition)}</Typography.Paragraph>

        <Typography.Paragraph style={{ marginTop: 16, marginBottom: 8 }} strong>
          验收标准
        </Typography.Paragraph>
        <Typography.Paragraph copyable>{fmt(record.acceptanceCriteria)}</Typography.Paragraph>
      </>
    );
  };

  return (
    <Drawer title="用例详情" width={520} open={open} onClose={onClose} destroyOnClose>
      {renderBody()}
    </Drawer>
  );
}
