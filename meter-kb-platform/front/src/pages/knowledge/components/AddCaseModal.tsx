import { useEffect, useState } from 'react';
import { Button, Input, Modal, Space, Typography } from 'antd';
import type { FileItem } from '../../../api/types';
import styles from './modals.module.css';

/** 评测分组预设（与后端内置口径一致，供快速选择） */
const EVAL_GROUP_PRESETS = ['故障类', '协议类', '校准规范类', '安全合规类', '通用'];

interface AddCaseModalProps {
  /** 目标文件；为 null 时弹窗关闭 */
  file: FileItem | null;
  /** 提交中 */
  submitting: boolean;
  onClose: () => void;
  /** 确认提交：把表单三字段交回页面，由页面调用 evalApi.createCase */
  onSubmit: (payload: { question: string; group: string; answer: string }) => void;
}

/** 加入评测用例弹窗：以当前文件为期望召回文档，生成一条回归用例 */
export default function AddCaseModal({ file, submitting, onClose, onSubmit }: AddCaseModalProps) {
  const [question, setQuestion] = useState('');
  const [group, setGroup] = useState('通用');
  const [answer, setAnswer] = useState('');

  // 每次打开 / 切换目标文件时重置表单并给出默认问题
  const open = !!file;
  useEffect(() => {
    if (open && file) {
      setQuestion(`关于《${file.fileName}》的关键内容`);
      setGroup('通用');
      setAnswer('');
    }
  }, [open, file]);

  return (
    <Modal
      open={open}
      title="加入评测用例"
      onCancel={onClose}
      onOk={() => onSubmit({ question, group, answer })}
      confirmLoading={submitting}
      okText="加入用例"
      destroyOnClose
    >
      <Space direction="vertical" size={12} className={styles.fullWidth}>
        <Typography.Text type="secondary" className={styles.hintText}>
          期望召回文档：<Typography.Text strong>{file?.fileName}</Typography.Text>
          （用例将归属「评测中心 → 用例集」，可作为该文档的回归基线）
        </Typography.Text>
        <div>
          <Typography.Text className={styles.fieldLabel}>用例问题</Typography.Text>
          <Input
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            className={styles.fieldControl}
          />
        </div>
        <div>
          <Typography.Text className={styles.fieldLabel}>归属分组</Typography.Text>
          <Input
            value={group}
            onChange={(event) => setGroup(event.target.value)}
            className={styles.fieldControl}
          />
          <Space size={6} wrap className={styles.presetRow}>
            {EVAL_GROUP_PRESETS.map((preset) => (
              <Button
                key={preset}
                size="small"
                type={group === preset ? 'primary' : 'default'}
                onClick={() => setGroup(preset)}
              >
                {preset}
              </Button>
            ))}
          </Space>
        </div>
        <div>
          <Typography.Text className={styles.fieldLabel}>预期标准答案（可选）</Typography.Text>
          <Input.TextArea
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            autoSize={{ minRows: 2, maxRows: 5 }}
            className={styles.fieldControl}
          />
        </div>
      </Space>
    </Modal>
  );
}
