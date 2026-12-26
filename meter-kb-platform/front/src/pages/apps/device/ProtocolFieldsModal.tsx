import { useEffect, useState } from 'react';
import { Modal, Space, Tag } from 'antd';
import { deviceApi } from '../../../api/device';
import type { DeviceField, DeviceProtocol } from '../../../api/device';
import { FieldsTable } from './common';
import styles from './ProtocolTab.module.css';

/** 协议 request / response 字段定义 */
type ProtocolFields = {
  name: string;
  endian: string;
  request: DeviceField[];
  response: DeviceField[];
};

interface ProtocolFieldsModalProps {
  proto: DeviceProtocol | null;
  onClose: () => void;
}

/** 字段定义查看弹窗：按协议拉取 request / response 字段表 */
export default function ProtocolFieldsModal({ proto, onClose }: ProtocolFieldsModalProps) {
  const [data, setData] = useState<ProtocolFields | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!proto) return;
    setData(null);
    setLoading(true);
    deviceApi
      .protocolFields(proto.id, 'request')
      .then(setData)
      .catch(() => onClose())
      .finally(() => setLoading(false));
    // 仅在切换协议时重新拉取
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [proto]);

  return (
    <Modal
      open={!!proto}
      title={`字段定义：${proto?.name ?? ''}`}
      width={880}
      footer={null}
      onCancel={onClose}
      destroyOnHidden
    >
      {loading ? (
        <div className={styles.modalLoading}>加载中…</div>
      ) : (
        <Space direction="vertical" size={16} className={styles.fullWidth}>
          <div>
            <Space className={styles.sectionGapSm}>
              <Tag color="blue">request 请求字段</Tag>
              {data?.endian ? <Tag>字节序 {data.endian}</Tag> : null}
            </Space>
            <FieldsTable fields={data?.request ?? []} />
          </div>
          <div>
            <div className={styles.sectionGapSm}>
              <Tag color="geekblue">response 响应字段</Tag>
            </div>
            <FieldsTable fields={data?.response ?? []} />
          </div>
        </Space>
      )}
    </Modal>
  );
}
