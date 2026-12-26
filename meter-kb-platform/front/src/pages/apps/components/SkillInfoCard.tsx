import { Space, Tag, Typography } from 'antd';
import styles from '../Skills.module.css';

/** 技能生效说明卡：讲清「对话自动命中 / 投标合规审核 / 本页运行」三条链路与工具白名单 */
export default function SkillInfoCard() {
  return (
    <Space direction="vertical" size={10} className={styles.fullWidth}>
      <Typography.Text className={styles.infoText}>
        <Tag color="green">对话自动命中</Tag>
        在「对话」中提问命中某技能的触发词且技能已启用时，会自动加载该技能的提示词与工具白名单，
        回答上方显示「已加载技能：xxx」标签。标记为需人工确认的技能在普通对话中会被阻止，并引导到本页面确认执行。
      </Typography.Text>
      <Typography.Text className={styles.infoText}>
        <Tag color="geekblue">投标合规审核</Tag>
        左侧「投标合规审核」使用《投标文件合规审核》技能的版本化提示词与字数上限，报告上方会显示技能标识。
      </Typography.Text>
      <Typography.Text className={styles.infoText}>
        <Tag color="cyan">本页面「运行」</Tag>
        对单个技能做完整运行时试跑（提示词 + 工具白名单 + 人工确认），用于验证技能效果，不影响正式链路。
      </Typography.Text>
      <Typography.Text type="secondary" className={styles.infoNote}>
        工具白名单：技能只能调用白名单内工具；启用 load_skill 时可按需动态加载其它已启用技能。
      </Typography.Text>
    </Space>
  );
}
