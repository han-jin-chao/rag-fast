import { Alert, Button, Space, Tag, Typography } from 'antd';
import { PlayCircleOutlined, ReloadOutlined, SyncOutlined } from '@ant-design/icons';
import { PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import type { SkillItem } from '../../api/skills';
import { useSkills } from './components/useSkills';
import { skillStatusMeta } from './components/skillMeta';
import SkillInfoCard from './components/SkillInfoCard';
import SkillDetailDrawer from './components/SkillDetailDrawer';
import SkillRunModal from './components/SkillRunModal';
import styles from './Skills.module.css';

/** 技能中心（移动）：单列技能卡片流 + 详情抽屉 + 运行弹窗 */
export default function SkillsMobile() {
  const { isAdmin } = useAuth();
  const ctrl = useSkills();

  const renderCard = (skill: SkillItem) => {
    const meta = skillStatusMeta(skill.status);
    const canRun = skill.status === 'active' && skill.usable !== false;
    return (
      <div key={skill.id} className={styles.mobileCard}>
        <div className={styles.mobileCardHeader}>
          <div className={styles.mobileCardTitle}>{skill.name}</div>
          <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
        </div>
        <div className={styles.mobileCardMeta}>
          {skill.id} · v{skill.version}
          {skill.category ? ` · ${skill.category}` : ''}
          {skill.owner ? ` · ${skill.owner}` : ''}
        </div>
        {(skill.triggers || []).length > 0 && (
          <div className={styles.tagRow}>
            {skill.triggers.map((t) => (
              <Tag key={t}>{t}</Tag>
            ))}
          </div>
        )}
        <div className={styles.tagRow}>
          {skill.human_review?.required && <Tag color="red">人工确认</Tag>}
          {((skill.permissions?.roles?.length ?? 0) > 0 ||
            (skill.permissions?.departments?.length ?? 0) > 0) && (
            <Tag color="purple">授权可见</Tag>
          )}
          {skill.valid_until && <Tag>至 {skill.valid_until}</Tag>}
          {skill.usable === false && <Tag>无权限/失效</Tag>}
        </div>
        <div className={styles.mobileCardFooter}>
          <Space size={8} wrap>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              disabled={!canRun}
              onClick={() => ctrl.openRun(skill)}
            >
              运行
            </Button>
            <Button onClick={() => ctrl.openDetail(skill)}>详情</Button>
            {isAdmin && (
              <Button onClick={() => ctrl.toggle(skill)}>
                {skill.status === 'active' ? '停用' : '启用'}
              </Button>
            )}
          </Space>
        </div>
      </div>
    );
  };

  return (
    <PageContainer
      title="技能中心"
      description="技能目录、治理标签、详情、启停与在线运行"
      extra={
        <Space wrap className={styles.fullWidth}>
          <Button icon={<SyncOutlined />} onClick={ctrl.reload} disabled={!isAdmin}>
            热加载
          </Button>
          <Button icon={<ReloadOutlined />} onClick={ctrl.load} loading={ctrl.loading}>
            刷新
          </Button>
        </Space>
      }
    >
      <SectionCard title="技能是怎么生效的" className={styles.sectionGap}>
        <SkillInfoCard />
      </SectionCard>

      <SectionCard title="技能清单" flush>
        {ctrl.errors.length > 0 && (
          <div className={styles.alertWrap}>
            <Alert
              type="warning"
              showIcon
              message="部分技能清单校验未通过"
              description={ctrl.errors.map((e) => `${e.path}: ${e.error}`).join('；')}
            />
          </div>
        )}
        <div className={styles.mobileList}>
          {ctrl.skills.length === 0 && !ctrl.loading ? (
            <Typography.Text type="secondary" className={styles.emptyText}>
              暂无技能
            </Typography.Text>
          ) : (
            ctrl.skills.map(renderCard)
          )}
        </div>
      </SectionCard>

      <SkillDetailDrawer open={ctrl.detailOpen} detail={ctrl.detail} onClose={ctrl.closeDetail} />
      <SkillRunModal ctrl={ctrl} />
    </PageContainer>
  );
}
