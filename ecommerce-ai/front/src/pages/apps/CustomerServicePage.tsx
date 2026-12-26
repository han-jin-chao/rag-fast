import { Tabs } from 'antd';
import { PageContainer } from '../../components/ui';
import HandoffPanel from './components/HandoffPanel';
import SatisfactionPanel from './components/SatisfactionPanel';
import TagPanel from './components/TagPanel';
import QcPanel from './components/QcPanel';
import styles from './CustomerServicePage.module.css';

/** AI 客服：人工接管 / 满意度 / 会话标签 / 质检（子区块拆到 components/） */
export default function CustomerServicePage() {
  const tabItems = [
    { key: 'handoff', label: '人工接管', children: <HandoffPanel /> },
    { key: 'satisfaction', label: '满意度', children: <SatisfactionPanel /> },
    { key: 'tags', label: '会话标签', children: <TagPanel /> },
    { key: 'qc', label: '质检', children: <QcPanel /> },
  ];

  return (
    <PageContainer title="AI 客服" description="人工接管、满意度回访、会话标签与质检规则管理">
      <div className={styles.tabsWrap}>
        <Tabs items={tabItems} />
      </div>
    </PageContainer>
  );
}
