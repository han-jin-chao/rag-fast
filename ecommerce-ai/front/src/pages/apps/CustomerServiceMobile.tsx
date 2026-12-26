import { useState } from 'react';
import { Segmented } from 'antd';
import { PageContainer } from '../../components/ui';
import HandoffPanel from './components/HandoffPanel';
import SatisfactionPanel from './components/SatisfactionPanel';
import TagPanel from './components/TagPanel';
import QcPanel from './components/QcPanel';
import styles from './CustomerServiceMobile.module.css';

type TabKey = 'handoff' | 'satisfaction' | 'tags' | 'qc';

const SEGMENTS: { label: string; value: TabKey }[] = [
  { label: '接管', value: 'handoff' },
  { label: '满意度', value: 'satisfaction' },
  { label: '标签', value: 'tags' },
  { label: '质检', value: 'qc' },
];

/** AI 客服（移动端）：分段控件 + 卡片列表，复用桌面端子区块 */
export default function CustomerServiceMobile() {
  const [active, setActive] = useState<TabKey>('handoff');

  return (
    <PageContainer title="AI 客服" description="人工接管、满意度回访、会话标签与质检">
      <Segmented
        block
        options={SEGMENTS}
        value={active}
        onChange={(v) => setActive(String(v) as TabKey)}
        className={styles.segmented}
      />
      <div className={styles.body}>
        {active === 'handoff' ? <HandoffPanel /> : null}
        {active === 'satisfaction' ? <SatisfactionPanel /> : null}
        {active === 'tags' ? <TagPanel /> : null}
        {active === 'qc' ? <QcPanel /> : null}
      </div>
    </PageContainer>
  );
}
