import { Space, Tag } from 'antd';
import type { TraceEvent } from '../../../api/types';
import styles from './chat.module.css';

interface TraceListProps {
  traces: TraceEvent[];
}

/** 工具 / 事件轨迹列表：智能问答与 Agent 协作共用 */
export default function TraceList({ traces }: TraceListProps) {
  return (
    <div className={styles.traceList}>
      {traces.map((t, i) => (
        <div key={i} className={styles.traceItem}>
          <Space size={6}>
            <Tag color="blue">{t.type || 'event'}</Tag>
            {t.agent ? <Tag color="geekblue">{t.agent}</Tag> : null}
            {t.name ? <b>{t.name}</b> : null}
          </Space>
          <pre className={styles.tracePre}>{t.content || JSON.stringify(t.data ?? {})}</pre>
        </div>
      ))}
    </div>
  );
}
