import { useState } from 'react';
import { Alert, Tabs } from 'antd';
import type { TabsProps } from 'antd';
import { PageContainer, SectionCard } from '../../components/ui';
import { RAG_GUARD_SECTIONS } from './components/ragGuardRegistry';
import type { RagGuardTabKey } from './components/ragGuardShared';
import styles from './RagGuardPage.module.css';

/**
 * RAG 质检中心（桌面端）：Tabs 编排七个质检子区块。
 *
 * 意图识别 / 术语识别 / 防幻觉校验 / 语料审核 / 上下文压缩 / 查询改写 / 意图体系，
 * 每个区块自持状态并独立调用接口，主页面只做编排。
 */
export default function RagGuardPage() {
  const [tab, setTab] = useState<RagGuardTabKey>('intent');

  const items: TabsProps['items'] = RAG_GUARD_SECTIONS.map(({ key, label, Comp }) => ({
    key,
    label,
    children: <Comp />,
  }));

  return (
    <PageContainer
      title="RAG 质检中心"
      description="意图识别 / 术语识别 / 防幻觉校验 / 语料审核，覆盖 RAG 全链路质量把控。"
    >
      <div className={styles.page}>
        <Alert
          type="info"
          showIcon
          message="四层防幻觉"
          description="引用校验 → 句子支撑 → 数字校验 → 拒答判定：四层任一不通过即判定不可信，触发降级拒答（blocked）。"
        />

        <SectionCard>
          <Tabs activeKey={tab} onChange={(key) => setTab(key as RagGuardTabKey)} items={items} />
        </SectionCard>
      </div>
    </PageContainer>
  );
}
