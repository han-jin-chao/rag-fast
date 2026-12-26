import { Tabs } from 'antd';
import { PageContainer } from '../../components/ui';
import CommissionSection from './components/CommissionSection';
import PeriodSection from './components/PeriodSection';
import RuleSection from './components/RuleSection';
import TargetSection from './components/TargetSection';
import { useAssessController } from './components/useAssessController';
import styles from './SalesAssessPage.module.css';

/** 销售考核（桌面端）：考核周期 / 目标与评分 / 考核规则 / 提成核算 */
export default function SalesAssessPage() {
  const controller = useAssessController();

  const tabItems = [
    { key: 'periods', label: '考核周期', children: <PeriodSection controller={controller} /> },
    { key: 'targets', label: '目标与评分', children: <TargetSection controller={controller} /> },
    { key: 'rules', label: '考核规则', children: <RuleSection controller={controller} /> },
    { key: 'commission', label: '提成核算', children: <CommissionSection controller={controller} /> },
  ];

  return (
    <PageContainer
      title="销售考核"
      description="维护考核周期、目标与评分、考核规则，并核算绩效提成"
    >
      <div className={styles.page}>
        <Tabs items={tabItems} />
      </div>
    </PageContainer>
  );
}
