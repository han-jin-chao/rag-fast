import { Alert, Button, Checkbox, Input, Modal, Space, Typography } from 'antd';
import { StopOutlined } from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { SkillsController } from './useSkills';
import styles from '../Skills.module.css';

interface SkillRunModalProps {
  ctrl: SkillsController;
}

/** 运行技能弹窗：按输入契约填写参数，人工确认后流式试跑并展示结果 */
export default function SkillRunModal({ ctrl }: SkillRunModalProps) {
  const { runSkill, running, confirmed, setConfirmed, runInputs, runReport } = ctrl;

  return (
    <Modal
      title={runSkill ? `运行技能：${runSkill.name}` : '运行技能'}
      open={!!runSkill}
      width={800}
      onCancel={ctrl.closeRun}
      footer={
        <Space>
          {running && (
            <Button icon={<StopOutlined />} onClick={ctrl.stopRun}>
              停止
            </Button>
          )}
          <Button onClick={ctrl.closeRun} disabled={running}>
            关闭
          </Button>
          <Button type="primary" loading={running} onClick={ctrl.run}>
            运行
          </Button>
        </Space>
      }
    >
      {runSkill && (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          {runSkill.usable === false && (
            <Alert
              type="error"
              showIcon
              message={runSkill.access_reason || '当前用户无权使用该技能'}
            />
          )}
          {runSkill.human_review?.required && (
            <Alert
              type="warning"
              showIcon
              message="高风险技能：需人工确认"
              description={`运行将写入确认审计；允许确认的角色：${(
                runSkill.human_review.approver_roles || ['ADMIN']
              ).join('、')}`}
            />
          )}
          {(runSkill.inputs || []).map((spec) => (
            <div key={spec.name}>
              <Typography.Text strong className={styles.fieldLabel}>
                {spec.label || spec.name}
                {spec.required ? ' *' : ''}
              </Typography.Text>
              <Input.TextArea
                rows={spec.name === 'document_text' || spec.name === 'data' ? 5 : 2}
                className={styles.fieldControl}
                placeholder={spec.description || ''}
                value={runInputs[spec.name] || ''}
                disabled={running}
                onChange={(e) => ctrl.setRunInput(spec.name, e.target.value)}
              />
            </div>
          ))}
          {runSkill.human_review?.required && (
            <Checkbox
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
              disabled={running}
            >
              我已核对输入资料与风险提示，确认按该技能流程处理
            </Checkbox>
          )}
          {(runReport || running) && (
            <div className={styles.runReport}>
              <div className={styles.runReportTitle}>执行结果</div>
              {runReport ? (
                <div className={`markdown-body ${styles.markdownWrap}`}>
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{runReport}</ReactMarkdown>
                </div>
              ) : (
                <Typography.Text type="secondary">正在执行…</Typography.Text>
              )}
            </div>
          )}
        </Space>
      )}
    </Modal>
  );
}
