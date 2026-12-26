import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Form, Input, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import { dwApi } from '../../../api';
import type { DwDaily } from '../../../api/types';
import { DataTable, EmptyState, FilterBar, SectionCard } from '../../../components/ui';
import MobilePager from './MobilePager';
import styles from './sections.module.css';

/** 每页条数：与后端默认分页一致 */
const PAGE_SIZE = 10;

/** 埋点上报表单值：事件名必填，属性为 JSON 字符串 */
interface TrackFormValues {
  eventName: string;
  channel?: string;
  sessionId?: string;
  props?: string;
}

interface TrackDailySectionProps {
  /** 上报 / 重算后刷新页面级概览计数 */
  onChanged?: () => void;
}

/** 埋点与日报：上报埋点事件、按日期查询日报明细、按当日重算聚合 */
export default function TrackDailySection({ onChanged }: TrackDailySectionProps) {
  const [trackForm] = Form.useForm<TrackFormValues>();
  const [daily, setDaily] = useState<DwDaily[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [aggregating, setAggregating] = useState(false);
  const [statDate, setStatDate] = useState('');

  const loadDaily = async (nextPage = 1, date = statDate) => {
    setLoading(true);
    try {
      const data = await dwApi.daily({
        page: nextPage,
        size: PAGE_SIZE,
        statDate: date || undefined,
      });
      setDaily(data.records);
      setTotal(data.total);
      setPage(nextPage);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDaily(1, '');
  }, []);

  const submitTrack = async (values: TrackFormValues) => {
    try {
      let props: Record<string, unknown> = {};
      if (values.props) {
        props = JSON.parse(values.props) as Record<string, unknown>;
      }
      await dwApi.track({
        eventName: values.eventName,
        channel: values.channel,
        sessionId: values.sessionId,
        props,
      });
      message.success('埋点已上报');
      trackForm.resetFields();
      onChanged?.();
      await loadDaily(1, '');
    } catch {
      message.error('埋点上报失败，请检查 props 是否为合法 JSON');
    }
  };

  const runAggregate = async () => {
    setAggregating(true);
    try {
      await dwApi.aggregate({ statDate: statDate || undefined });
      message.success('已按当日重算');
      onChanged?.();
      await loadDaily(1);
    } catch {
      // 拦截器已提示
    } finally {
      setAggregating(false);
    }
  };

  const columns: ColumnsType<DwDaily> = [
    { title: '日期', dataIndex: 'statDate', width: 130 },
    { title: '指标', dataIndex: 'metricCode', width: 160 },
    { title: '维度', dataIndex: 'dimension', width: 110 },
    { title: '维度值', dataIndex: 'dimValue', width: 130 },
    { title: '指标值', dataIndex: 'metricValue', width: 110 },
  ];

  const renderMobileCard = (record: DwDaily): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div>
          <div className={styles.cardTitle}>{record.statDate}</div>
          <div className={styles.cardMeta}>{record.metricCode}</div>
        </div>
        <div className={styles.cardMetricValue}>{record.metricValue}</div>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>维度</div>
          <div className={styles.fieldValue}>{record.dimension || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>维度值</div>
          <div className={styles.fieldValue}>{record.dimValue || '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <div className={styles.stack}>
      <SectionCard title="上报埋点" description="手动上报事件，用于验证埋点链路与补录数据">
        <Form
          form={trackForm}
          layout="inline"
          className={styles.trackForm}
          onFinish={(values) => void submitTrack(values)}
        >
          <Form.Item name="eventName" label="事件名" rules={[{ required: true }]}>
            <Input placeholder="如 product_view" />
          </Form.Item>
          <Form.Item name="channel" label="渠道">
            <Input placeholder="如 web / app" />
          </Form.Item>
          <Form.Item name="sessionId" label="会话ID">
            <Input placeholder="可选" />
          </Form.Item>
          <Form.Item name="props" label="属性JSON">
            <Input.TextArea rows={1} className={styles.propsInput} placeholder='{"channel":"web"}' />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit">
              上报
            </Button>
          </Form.Item>
        </Form>
      </SectionCard>

      <SectionCard title="日报明细" description="按指标 + 维度聚合后的每日数值">
        <div className={styles.filterWrap}>
          <FilterBar
            renderFields={() => (
              <Input
                className={styles.dateInput}
                placeholder="统计日期 yyyy-MM-dd"
                value={statDate}
                allowClear
                onChange={(event) => setStatDate(event.target.value)}
              />
            )}
            onSearch={() => void loadDaily(1)}
            onReset={() => {
              setStatDate('');
              void loadDaily(1, '');
            }}
            extra={
              <Button
                icon={<ReloadOutlined />}
                loading={aggregating}
                onClick={() => void runAggregate()}
              >
                按当日重算
              </Button>
            }
          />
        </div>
        <DataTable<DwDaily>
          rowKey="id"
          columns={columns}
          dataSource={daily}
          loading={loading}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (next) => void loadDaily(next),
          }}
          emptyText={<EmptyState title="暂无日报数据" description="上报埋点后点击「按当日重算」生成日报" />}
          mobileTitle={(record) => record.statDate}
          renderMobileCard={renderMobileCard}
        />
        <MobilePager
          current={page}
          pageSize={PAGE_SIZE}
          total={total}
          onChange={(next) => void loadDaily(next)}
        />
      </SectionCard>
    </div>
  );
}
