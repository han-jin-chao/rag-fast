import { InputNumber, Modal } from 'antd';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './ScoreModal.module.css';

interface ScoreModalProps {
  model: EvalCenterModel;
}

/** 轨迹评分弹窗：0~100 分 */
export default function ScoreModal({ model }: ScoreModalProps) {
  return (
    <Modal
      title={`评分：#${model.scoring?.id ?? ''}`}
      open={model.scoreModal}
      onCancel={() => model.setScoreModal(false)}
      onOk={() => void model.submitScore()}
      okText="保存"
    >
      <InputNumber
        min={0}
        max={100}
        value={model.scoreValue}
        onChange={(value) => model.setScoreValue(value ?? 0)}
        className={styles.input}
        addonAfter="分"
      />
    </Modal>
  );
}
