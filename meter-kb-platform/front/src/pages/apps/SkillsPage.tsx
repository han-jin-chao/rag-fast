import { Button, Space, Tag, Typography, Alert } from 'antd';
import { PlayCircleOutlined, ReloadOutlined, SyncOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import type { SkillItem } from '../../api/skills';
import { useSkills } from './components/useSkills';
import { skillStatusMeta } from './components/skillMeta';
import SkillInfoCard from './components/SkillInfoCard';
import SkillDetailDrawer from './components/SkillDetailDrawer';
import SkillRunModal from './components/SkillRunModal';
import styles from './Skills.module.css';

/** 技能中心（桌面）：技能目录、治理标签、详情、启停、热加载与在线运行 */
export default function SkillsPage() {
  const { isAdmin } = useAuth();
  const ctrl = useSkills();

  const columns: ColumnsType<SkillItem> = [
    {
      title: '技能',
      key: 'name',
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <span className={styles.skillName}>{r.name}</span>
          <Typography.Text type="secondary" className={styles.skillMeta}>
            {r.id} · v{r.version}
          </Typography.Text>
        </Space>
      ),
    },
    { title: '分类', dataIndex: 'category', width: 110 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: string) => {
        const meta = skillStatusMeta(status);
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    { title: '负责人', dataIndex: 'owner', width: 100 },
    {
      title: '治理',
      key: 'governance',
      width: 170,
      render: (_, r) => (
        <Space size={4} wrap>
          {r.human_review?.required && <Tag color="red">人工确认</Tag>}
          {((r.permissions?.roles?.length ?? 0) > 0 ||
            (r.permissions?.departments?.length ?? 0) > 0) && <Tag color="purple">授权可见</Tag>}
          {r.valid_until && <Tag>至 {r.valid_until}</Tag>}
          {r.usable === false && <Tag>无权限/失效</Tag>}
        </Space>
      ),
    },
    {
      title: '触发场景',
      dataIndex: 'triggers',
      render: (triggers: string[]) => (
        <Space size={4} wrap>
          {(triggers || []).map((t) => (
            <Tag key={t}>{t}</Tag>
          ))}
        </Space>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 230,
      render: (_, r) => (
        <Space size={4} wrap>
          <Button
            size="small"
            type="primary"
            icon={<PlayCircleOutlined />}
            disabled={r.status !== 'active' || r.usable === false}
            title={r.usable === false ? r.access_reason : undefined}
            onClick={() => ctrl.openRun(r)}
          >
            运行
          </Button>
          <Button size="small" onClick={() => ctrl.openDetail(r)}>
            详情
          </Button>
          {isAdmin && (
            <Button size="small" onClick={() => ctrl.toggle(r)}>
              {r.status === 'active' ? '停用' : '启用'}
            </Button>
          )}
        </Space>
      ),
    },
  ];

  const mobileActions = (r: SkillItem) => (
    <Space size={4} wrap>
      <Button
        size="small"
        type="primary"
        disabled={r.status !== 'active' || r.usable === false}
        onClick={() => ctrl.openRun(r)}
      >
        运行
      </Button>
      <Button size="small" onClick={() => ctrl.openDetail(r)}>
        详情
      </Button>
      {isAdmin && (
        <Button size="small" onClick={() => ctrl.toggle(r)}>
          {r.status === 'active' ? '停用' : '启用'}
        </Button>
      )}
    </Space>
  );

  return (
    <PageContainer
      title="技能中心"
      description="企业级 Skill：版本、负责人、触发词、输入契约、工具白名单与长度限制，支持热加载、启停、在线运行与审计"
      extra={
        <Space wrap>
          <Button
            icon={<SyncOutlined />}
            onClick={ctrl.reload}
            disabled={!isAdmin}
          >
            热加载技能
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
        <DataTable<SkillItem>
          rowKey="id"
          loading={ctrl.loading}
          columns={columns}
          dataSource={ctrl.skills}
          pagination={false}
          emptyText="暂无技能"
          mobileActions={mobileActions}
        />
      </SectionCard>

      <SkillDetailDrawer open={ctrl.detailOpen} detail={ctrl.detail} onClose={ctrl.closeDetail} />
      <SkillRunModal ctrl={ctrl} />
    </PageContainer>
  );
}
