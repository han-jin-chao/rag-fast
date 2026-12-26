import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Input,
  InputNumber,
  Popconfirm,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  message,
} from 'antd';
import { ReloadOutlined, SaveOutlined } from '@ant-design/icons';
import { configApi } from '../../api';
import { EmptyState, PageContainer, SectionCard } from '../../components/ui';
import styles from './Config.module.css';

/** 控件类型：由后端配置值推导，select 需要 options 元数据 */
type ConfigKind = 'boolean' | 'number' | 'string' | 'json' | 'select';

/** 下拉选项（select 控件用） */
interface ConfigOption {
  label: string;
  value: string;
}

/** 归一化后的配置项 */
interface ConfigEntry {
  key: string;
  value: unknown;
  group: string;
  description?: string;
  kind: ConfigKind;
  min?: number;
  max?: number;
  step?: number;
  options?: ConfigOption[];
}

/** 字符串转有限数字；无法转换返回 undefined */
function toNumber(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value))) {
    return Number(value);
  }
  return undefined;
}

/** 归一化 options：支持字符串数组与 { label, value } 对象数组 */
function toOptions(value: unknown): ConfigOption[] | undefined {
  if (!Array.isArray(value) || value.length === 0) return undefined;
  const options: ConfigOption[] = [];
  for (const item of value) {
    if (typeof item === 'string') {
      options.push({ label: item, value: item });
    } else if (item && typeof item === 'object') {
      const o = item as Record<string, unknown>;
      const raw = o.value ?? o.label ?? o.name;
      if (raw === undefined || raw === null) continue;
      options.push({ label: String(o.label ?? o.name ?? raw), value: String(raw) });
    }
  }
  return options.length > 0 ? options : undefined;
}

/** 按值类型推导控件类型 */
function inferKind(value: unknown): ConfigKind {
  if (typeof value === 'boolean') return 'boolean';
  if (typeof value === 'number') return 'number';
  if (value !== null && typeof value === 'object') return 'json';
  return 'string';
}

/** 构造配置项，同时读取后端可能携带的 min / max / step / options 元数据 */
function buildEntry(
  key: string,
  value: unknown,
  source: Record<string, unknown> | undefined,
  group = '默认',
  description?: string,
): ConfigEntry {
  const options = source ? toOptions(source.options) : undefined;
  return {
    key,
    value,
    group,
    description,
    kind: options ? 'select' : inferKind(value),
    min: source ? toNumber(source.min) : undefined,
    max: source ? toNumber(source.max) : undefined,
    step: source ? toNumber(source.step) : undefined,
    options,
  };
}

/** 将后端返回的未知结构归一化为 key-value 配置项 */
function normalize(raw: unknown): ConfigEntry[] {
  if (Array.isArray(raw)) {
    return raw.map((item, i) => {
      if (item && typeof item === 'object') {
        const o = item as Record<string, unknown>;
        return buildEntry(
          String(o.key ?? o.name ?? `item_${i}`),
          o.value !== undefined ? o.value : o,
          o,
          String(o.group ?? '默认'),
          o.description ? String(o.description) : undefined,
        );
      }
      return buildEntry(`item_${i}`, item, undefined);
    });
  }
  if (raw && typeof raw === 'object') {
    const wrapper = raw as Record<string, unknown>;
    // 后端契约：{ configs: [{ configKey, configValue, description }], map: { key: value } }
    if (Array.isArray(wrapper.configs)) {
      return (wrapper.configs as unknown[]).map((item, i) => {
        const o = (item && typeof item === 'object' ? item : {}) as Record<string, unknown>;
        return buildEntry(
          String(o.configKey ?? o.key ?? o.name ?? `item_${i}`),
          o.configValue !== undefined ? o.configValue : o.value,
          o,
          String(o.group ?? '默认'),
          o.description ? String(o.description) : undefined,
        );
      });
    }
    return Object.entries(wrapper).map(([k, v]) => {
      if (v && typeof v === 'object' && !Array.isArray(v) && 'value' in v) {
        const o = v as Record<string, unknown>;
        return buildEntry(
          String(o.key ?? k),
          o.value,
          o,
          String(o.group ?? '默认'),
          o.description ? String(o.description) : undefined,
        );
      }
      return buildEntry(k, v, undefined);
    });
  }
  return [];
}

/** 单个配置项编辑器：控件类型分支与后端 schema.type 对应 */
function ValueEditor({ entry, onChange }: { entry: ConfigEntry; onChange: (v: unknown) => void }) {
  switch (entry.kind) {
    case 'boolean':
      return (
        <Switch
          checked={Boolean(entry.value)}
          checkedChildren="开"
          unCheckedChildren="关"
          onChange={onChange}
        />
      );
    case 'number':
      return (
        <InputNumber
          className={styles.control}
          min={entry.min}
          max={entry.max}
          step={entry.step}
          value={Number(entry.value) || 0}
          onChange={(v) => onChange(v ?? 0)}
        />
      );
    case 'select':
      return (
        <Select
          className={styles.control}
          value={(entry.value as string | number | null | undefined) ?? undefined}
          options={entry.options}
          onChange={onChange}
        />
      );
    case 'json':
      return (
        <Input.TextArea
          className={styles.control}
          value={
            typeof entry.value === 'string'
              ? entry.value
              : JSON.stringify(entry.value ?? '', null, 2)
          }
          onChange={(e) => onChange(e.target.value)}
          autoSize={{ minRows: 2, maxRows: 8 }}
        />
      );
    default: {
      const str = String(entry.value ?? '');
      if (str.length > 80) {
        return (
          <Input.TextArea
            className={styles.control}
            value={str}
            onChange={(e) => onChange(e.target.value)}
            autoSize={{ minRows: 2, maxRows: 6 }}
          />
        );
      }
      return (
        <Input
          allowClear
          className={styles.control}
          value={str}
          onChange={(e) => onChange(e.target.value)}
        />
      );
    }
  }
}

/** 配置中心（桌面端，仅 ADMIN）：按后端 schema 分组动态渲染，仅提交有改动的项 */
export default function ConfigPage() {
  const [entries, setEntries] = useState<ConfigEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cleared, setCleared] = useState(false);
  /** 初始快照（key → value），用于 diff 出真正被修改的项 */
  const initialRef = useRef<Record<string, unknown>>({});

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const raw = await configApi.get();
      const next = normalize(raw);
      setEntries(next);
      initialRef.current = Object.fromEntries(next.map((e) => [e.key, e.value]));
      setCleared(false);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const update = (key: string, value: unknown) => {
    setEntries((prev) => prev.map((e) => (e.key === key ? { ...e, value } : e)));
  };

  /** 按初始快照 diff，只保留被修改过的项；json 项若为字符串尝试解析 */
  const buildPatch = (): Record<string, unknown> => {
    const patch: Record<string, unknown> = {};
    const initial = initialRef.current;
    for (const e of entries) {
      if (JSON.stringify(e.value) === JSON.stringify(initial[e.key])) continue;
      if (e.kind === 'json' && typeof e.value === 'string') {
        try {
          patch[e.key] = JSON.parse(e.value);
        } catch {
          patch[e.key] = e.value;
        }
      } else {
        patch[e.key] = e.value;
      }
    }
    return patch;
  };

  const save = async () => {
    const patch = buildPatch();
    if (Object.keys(patch).length === 0) {
      message.info('没有需要保存的修改');
      return;
    }
    setSaving(true);
    try {
      await configApi.save(patch);
      initialRef.current = Object.fromEntries(entries.map((e) => [e.key, e.value]));
      message.success('配置已保存');
    } catch {
      // 拦截器已提示
    } finally {
      setSaving(false);
    }
  };

  const handleClear = async () => {
    try {
      await configApi.remove();
      setEntries([]);
      initialRef.current = {};
      setCleared(true);
      message.success('配置已清空');
    } catch {
      // 拦截器已提示
    }
  };

  const groups = Array.from(new Set(entries.map((e) => e.group)));

  return (
    <PageContainer
      title="配置中心"
      description="按分组编辑平台运行时配置，保存后即时生效；仅提交有改动的配置项。"
      extra={
        <Space wrap>
          <Button icon={<ReloadOutlined />} onClick={load}>
            重置
          </Button>
          <Popconfirm
            title="清空配置"
            description="该操作将删除平台运行时配置，确认继续？"
            okText="清空"
            okButtonProps={{ danger: true }}
            cancelText="取消"
            onConfirm={handleClear}
          >
            <Button danger>清空配置</Button>
          </Popconfirm>
          <Button type="primary" icon={<SaveOutlined />} loading={saving} onClick={save}>
            保存
          </Button>
        </Space>
      }
    >
      <div className={styles.page}>
        <Alert
          type="info"
          showIcon
          message="配置按分组展示，修改后点击右上角「保存」生效（仅提交有改动的项）。"
        />

        {loading ? (
          <SectionCard>
            <div className={styles.loadingWrap}>
              <Spin />
            </div>
          </SectionCard>
        ) : entries.length === 0 ? (
          <SectionCard>
            <EmptyState
              title={cleared ? '配置已清空' : '暂无配置项'}
              description={
                cleared ? '点击「重置」可重新拉取后端配置。' : '后端 /api/admin/config 暂无配置项。'
              }
            />
          </SectionCard>
        ) : (
          groups.map((g) => {
            const groupEntries = entries.filter((e) => e.group === g);
            return (
              <SectionCard
                key={g}
                title={<Tag color="orange">{g}</Tag>}
                extra={<span className={styles.groupKey}>{groupEntries.length} 项</span>}
              >
                <div className={styles.fieldGrid}>
                  {groupEntries.map((e) => (
                    <div className={styles.field} key={e.key}>
                      <span className={styles.fieldLabel}>{e.description || e.key}</span>
                      <ValueEditor entry={e} onChange={(v) => update(e.key, v)} />
                      {e.description ? <span className={styles.fieldKey}>{e.key}</span> : null}
                    </div>
                  ))}
                </div>
              </SectionCard>
            );
          })
        )}
      </div>
    </PageContainer>
  );
}
