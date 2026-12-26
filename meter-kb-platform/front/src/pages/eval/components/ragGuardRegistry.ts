import type { ComponentType } from 'react';
import { RAG_GUARD_TABS } from './ragGuardShared';
import type { RagGuardTabKey } from './ragGuardShared';
import RagGuardCompressSection from './RagGuardCompressSection';
import RagGuardCorpusSection from './RagGuardCorpusSection';
import RagGuardIntentSection from './RagGuardIntentSection';
import RagGuardRewriteSection from './RagGuardRewriteSection';
import RagGuardTaxonomySection from './RagGuardTaxonomySection';
import RagGuardTermsSection from './RagGuardTermsSection';
import RagGuardVerifySection from './RagGuardVerifySection';

/** 页签键 → 区块组件（桌面 Tabs 与移动分段控件共用） */
const COMPONENTS: Record<RagGuardTabKey, ComponentType> = {
  intent: RagGuardIntentSection,
  terms: RagGuardTermsSection,
  verify: RagGuardVerifySection,
  corpus: RagGuardCorpusSection,
  compress: RagGuardCompressSection,
  rewrite: RagGuardRewriteSection,
  taxonomy: RagGuardTaxonomySection,
};

/** 页签清单：key + 标签 + 组件，顺序与 RAG_GUARD_TABS 一致 */
export const RAG_GUARD_SECTIONS = RAG_GUARD_TABS.map(({ key, label }) => ({
  key,
  label,
  Comp: COMPONENTS[key],
}));
