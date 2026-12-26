import { useState } from 'react';
import { Alert } from 'antd';
import { PageContainer } from '../../components/ui';
import { RAG_GUARD_SECTIONS } from './components/ragGuardRegistry';
import type { RagGuardTabKey } from './components/ragGuardShared';
import styles from './RagGuardMobile.module.css';

/**
 * RAG 质检中心（移动端）：分段控件切换七个质检子区块。
 *
 * 七个区块常驻挂载（仅切换显隐），切换不丢状态；表格由 DataTable 自动降级为卡片列表，
 * 触控目标 ≥44px，无横向滚动。
 */
export default function RagGuardMobile() {
  const [tab, setTab] = useState<RagGuardTabKey>('intent');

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
          description="引用校验 → 句子支撑 → 数字校验 → 拒答判定：任一不通过即触发降级拒答（blocked）。"
        />

        <div className={styles.segmented} role="tablist">
          {RAG_GUARD_SECTIONS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              className={[styles.segment, tab === key ? styles.segmentActive : '']
                .filter(Boolean)
                .join(' ')}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className={styles.tabBody}>
          {RAG_GUARD_SECTIONS.map(({ key, Comp }) => (
            <div key={key} className={tab === key ? styles.pane : styles.paneHidden}>
              <Comp />
            </div>
          ))}
        </div>
      </div>
    </PageContainer>
  );
}
