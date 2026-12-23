import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  InputNumber,
  Modal,
  Space,
  Switch,
  Tag,
  message,
} from 'antd';
import { ReloadOutlined, SaveOutlined } from '@ant-design/icons';
import { configApi } from '../api';

type ConfigKind = 'boolean' | 'number' | 'string' | 'json';

interface ConfigEntry {
  key: string;
  value: unknown;
  group: string;
  description?: string;
  kind: ConfigKind;
}

/** 将后端返回的未知结构归一化为 key-value 配置项 */
function normalize(raw: unknown): ConfigEntry[] {
  const toEntry = (key: string, value: unknown, group = '默认', description?: string): ConfigEntry => {
    let kind: ConfigKind = 'string';
    if (typeof value === 'boolean') kind = 'boolean';
    else if (typeof value === 'number') kind = 'number';
    else if (value !== null && typeof value === 'object') kind = 'json';
    return { key, value, group, description, kind };
  };

  if (Array.isArray(raw)) {
    return raw.map((item, i) => {
      if (item && typeof item === 'object') {
        const o = item as Record<string, unknown>;
        return toEntry(
          String(o.key ?? o.name ?? `item_${i}`),
          o.value !== undefined ? o.value : o,
          String(o.group ?? '默认'),
          o.description ? String(o.description) : undefined
        );
      }
      return toEntry(`item_${i}`, item);
    });
  }
  if (raw && typeof raw === 'object') {
    return Object.entries(raw as Record<string, unknown>).map(([k, v]) => {
      if (v && typeof v === 'object' && !Array.isArray(v) && 'value' in v) {
        const o = v as Record<string, unknown>;
        return toEntry(
          String(o.key ?? k),
          o.value,
          String(o.group ?? '默认'),
          o.description ? String(o.description) : undefined
        );
      }
      return toEntry(k, v);
    });
  }
  return [];
}

function ValueEditor({ entry, onChange }: { entry: ConfigEntry; onChange: (v: unknown) => void }) {
  if (entry.kind === 'boolean') {
    return <Switch checked={!!entry.value} onChange={onChange} />;
  }
  if (entry.kind === 'number') {
    return (
      <InputNumber
        value={Number(entry.value) || 0}
        onChange={(v) => onChange(v ?? 0)}
        style={{ width: '100%' }}
      />
    );
  }
  if (entry.kind === 'json') {
    return (
      <Input.TextArea
        value={
          typeof entry.value === 'string'
            ? entry.value
            : JSON.stringify(entry.value ?? '', null, 2)
        }
        onChange={(e) => onChange(e.target.value)}
        autoSize={{ minRows: 2, maxRows: 8 }}
      />
    );
  }
  const str = String(entry.value ?? '');
  if (str.length > 80) {
    return (
      <Input.TextArea
        value={str}
        onChange={(e) => onChange(e.target.value)}
        autoSize={{ minRows: 2, maxRows: 6 }}
      />
    );
  }
  return <Input value={str} onChange={(e) => onChange(e.target.value)} />;
}

/** 配置中心（ADMIN）：按分组编辑运行时配置 */
export default function ConfigCenter() {
  const [entries, setEntries] = useState<ConfigEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cleared, setCleared] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const raw = await configApi.get();
      setEntries(normalize(raw));
      setCleared(false);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const update = (key: string, value: unknown) => {
    setEntries((prev) => prev.map((e) => (e.key === key ? { ...e, value } : e)));
  };

  const save = async () => {
    // TODO: 后端 /admin/config 结构未明确，这里按 key-value 对象提交，联调时按实际结构调整
    const payload: Record<string, unknown> = {};
    for (const e of entries) {
      if (e.kind === 'json' && typeof e.value === 'string') {
        try {
          payload[e.key] = JSON.parse(e.value);
        } catch {
          payload[e.key] = e.value;
        }
      } else {
        payload[e.key] = e.value;
      }
    }
    setSaving(true);
    try {
      await configApi.save(payload);
      message.success('配置已保存');
    } catch {
      // 拦截器已提示
    } finally {
      setSaving(false);
    }
  };

  const clear = () => {
    Modal.confirm({
      title: '清空配置',
      content: '该操作将删除平台运行时配置，确认继续？',
      okButtonProps: { danger: true },
      onOk: async () => {
        await configApi.remove();
        setEntries([]);
        setCleared(true);
        message.success('配置已清空');
      },
    });
  };

  const groups = Array.from(new Set(entries.map((e) => e.group)));

  return (
    <div>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <span className="page-hero-title">配置中心</span>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>
            重置
          </Button>
          <Button onClick={clear}>清空配置</Button>
          <Button type="primary" icon={<SaveOutlined />} loading={saving} onClick={save}>
            保存
          </Button>
        </Space>
      </div>
      <Alert
        type="info"
        showIcon
        message="配置按分组展示，修改后点击右上角保存生效"
        style={{ marginBottom: 12 }}
      />
      {loading ? (
        <Card className="enterprise-card">加载中…</Card>
      ) : entries.length === 0 ? (
        <Card className="enterprise-card">
          <Empty description={cleared ? '配置已清空' : '暂无配置项'} />
        </Card>
      ) : (
        groups.map((g) => (
          <Card
            className="enterprise-card"
            title={<Tag color="blue">{g}</Tag>}
            key={g}
            style={{ marginBottom: 16 }}
          >
            {entries
              .filter((e) => e.group === g)
              .map((e) => (
                <div
                  key={e.key}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '260px 1fr',
                    gap: 16,
                    alignItems: 'center',
                    padding: '8px 0',
                    borderBottom: '1px solid #f5f5f5',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>{e.description || e.key}</div>
                    <div style={{ fontSize: 12, color: '#bfbfbf' }}>{e.key}</div>
                  </div>
                  <ValueEditor entry={e} onChange={(v) => update(e.key, v)} />
                </div>
              ))}
          </Card>
        ))
      )}
    </div>
  );
}
