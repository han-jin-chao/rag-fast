import { Tabs } from 'antd';
import EvalCasesPage from './EvalCases';
import EvalRunsPage from './EvalRuns';

/** 评测管理平台入口：用例集 + 批次评测 两个页签 */
export default function EvalPage() {
  return (
    <Tabs
      items={[
        { key: 'runs', label: '批量评测', children: <EvalRunsPage /> },
        { key: 'cases', label: '评测用例集', children: <EvalCasesPage /> },
      ]}
    />
  );
}
