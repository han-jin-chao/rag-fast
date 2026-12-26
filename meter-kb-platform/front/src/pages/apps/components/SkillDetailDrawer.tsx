import { Drawer, Space, Tag, Typography } from 'antd';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { StatusTag } from '../../../components/ui';
import type { SkillItem } from '../../../api/skills';
import { skillStatusMeta } from './skillMeta';
import styles from '../Skills.module.css';

interface SkillDetailDrawerProps {
  open: boolean;
  detail: SkillItem | null;
  onClose: () => void;
}

/** 技能详情抽屉：完整定义（触发场景、工具白名单、权限、有效期、输入契约与 Prompt） */
export default function SkillDetailDrawer({ open, detail, onClose }: SkillDetailDrawerProps) {
  const meta = detail ? skillStatusMeta(detail.status) : null;

  return (
    <Drawer
      title={detail ? `${detail.name}（${detail.id} v${detail.version}）` : '技能详情'}
      width={760}
      open={open}
      onClose={onClose}
    >
      {detail && meta ? (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          <Typography.Text>{detail.description}</Typography.Text>
          <Space wrap>
            <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
            <Tag>{detail.category}</Tag>
            <Tag>{detail.owner || '未指定负责人'}</Tag>
            {detail.checksum && <Tag>校验码 {detail.checksum}</Tag>}
          </Space>
          <div>
            <Typography.Text strong>触发场景：</Typography.Text>
            {(detail.triggers || []).join('、')}
          </div>
          <div>
            <Typography.Text strong>可用工具：</Typography.Text>
            {(detail.allowed_tools || []).join('、') || '无'}
          </div>
          <div>
            <Typography.Text strong>权限：</Typography.Text>
            角色{' '}
            {detail.permissions?.roles?.length ? detail.permissions.roles.join('、') : '不限'}；部门{' '}
            {detail.permissions?.departments?.length
              ? detail.permissions.departments.join('、')
              : '不限'}
          </div>
          <div>
            <Typography.Text strong>有效期：</Typography.Text>
            {detail.valid_from || '不限'} 至 {detail.valid_until || '不限'}
          </div>
          <div>
            <Typography.Text strong>人工确认：</Typography.Text>
            {detail.human_review?.required
              ? `需要，确认角色：${(detail.human_review.approver_roles || ['ADMIN']).join('、')}`
              : '不需要'}
          </div>
          <div>
            <Typography.Text strong>失败回退：</Typography.Text>
            {detail.fallback?.strategy || 'message'}
          </div>
          <div>
            <Typography.Text strong>输入契约：</Typography.Text>
            {(detail.inputs || []).map((s) => (
              <div key={s.name}>
                - {s.name}（{s.label || s.description || ''}，{s.required ? '必填' : '可选'}）
              </div>
            ))}
          </div>
          <div>
            <Typography.Text strong>操作规范（Prompt）：</Typography.Text>
            <div className={`markdown-body ${styles.markdownWrap}`}>
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{detail.prompt || ''}</ReactMarkdown>
            </div>
          </div>
        </Space>
      ) : null}
    </Drawer>
  );
}
