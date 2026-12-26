import { useState } from 'react';
import { Segmented } from 'antd';
import { PageContainer } from '../../components/ui';
import CommissionSection from './components/CommissionSection';
import PeriodSection from './components/PeriodSection';
import RuleSection from './components/RuleSection';
import TargetSection from './components/TargetSection';
import { useAssessController } from './components/useAssessController';
import styles from './SalesAssessMobile.module.css';

type SectionKey = 'periods' | 'targets' | 'rules' | 'commission';

const SECTION_OPTIONS = [
  { label: '考核周期', value: 'periods' },
  { label: '目标评分', value: 'targets' },
  { label: '考核规则', value: 'rules' },
  { label: '提成核算', value: 'commission' },
];

/** 销售考核（移动端）：分段控件切换区块，列表降级为卡片 */
export default function SalesAssessMobile() {
  const controller = useAssessController();
  const [section, setSection] = useState<SectionKey>('periods');

  return (
    <PageContainer
      title="销售考核"
      description="考核周期、目标评分、规则与提成核算"
      className={styles.page}
    >
      <Segmented
        className={styles.segmented}
        block
        value={section}
        options={SECTION_OPTIONS}
        onChange={(value) => setSection(value as SectionKey)}
      />
      <div className={styles.body}>
        {section === 'periods' ? <PeriodSection controller={controller} /> : null}
        {section === 'targets' ? <TargetSection controller={controller} /> : null}
        {section === 'rules' ? <RuleSection controller={controller} /> : null}
        {section === 'commission' ? <CommissionSection controller={controller} /> : null}
      </div>
    </PageContainer>
  );
}
