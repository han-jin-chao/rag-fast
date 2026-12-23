import { Card, Empty } from 'antd';

interface PlaceholderProps {
  /** 页面标题 */
  title: string;
  /** 补充说明 */
  description?: string;
}

/** 通用占位页：路由已就绪、页面待后续任务实现 */
export default function Placeholder({ title, description }: PlaceholderProps) {
  return (
    <Card className="enterprise-card">
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">{title}</span>
      </div>
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={description || '该页面正在建设中，敬请期待'}
      />
    </Card>
  );
}
