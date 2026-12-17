import { useEffect, useState } from 'react';
import { Card, Col, Row, Statistic } from 'antd';
import {
  AuditOutlined,
  CommentOutlined,
  FileTextOutlined,
  TeamOutlined,
} from '@ant-design/icons';
import { statsApi } from '../api';
import type { Stats } from '../api/types';

/** 仪表盘：4 个统计卡片 */
export default function DashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    statsApi
      .get()
      .then(setStats)
      .finally(() => setLoading(false));
  }, []);

  const cards = [
    { title: '用户总数', value: stats?.userCount, icon: <TeamOutlined />, color: '#1677ff' },
    { title: '文件总数', value: stats?.fileCount, icon: <FileTextOutlined />, color: '#52c41a' },
    { title: '会话总数', value: stats?.conversationCount, icon: <CommentOutlined />, color: '#722ed1' },
    { title: '待审核文件', value: stats?.pendingCount, icon: <AuditOutlined />, color: '#fa8c16' },
  ];

  return (
    <div>
      <Row gutter={[16, 16]}>
        {cards.map((card) => (
          <Col xs={24} sm={12} lg={6} key={card.title}>
            <Card loading={loading}>
              <Statistic
                title={card.title}
                value={card.value ?? 0}
                prefix={<span style={{ color: card.color }}>{card.icon}</span>}
              />
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}