import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Input,
  InputNumber,
  Popconfirm,
  Select,
  Spin,
  Switch,
  message,
} from 'antd';
import { ReloadOutlined, SaveOutlined } from '@ant-design/icons';
import { configApi } from '../../api';
import { useAuth } from '../../context/AuthContext';
import { EmptyState, PageContainer, SectionCard } from '../../components/ui';
import styles from './Config.module.css';

/** 单个字段的元数据（与后端 CONFIG_SCHEMA 一致） */
interface FieldMeta {
  key: string;
  label: string;
  type: 'string' | 'number' | 'boolean' | 'secret' | 'text' | 'select';
  min?: number;
  max?: number;
  step?: number;
  options?: Array<string | { label: string; value: string }>;
}

/** 配置段的元数据 */
interface SectionMeta {
  label: string;
  fields: FieldMeta[];
  /** RAG 段使用 children 渲染 fast / deep 子表单 */
  children?: Record<string, { label: string; fields: FieldMeta[] }>;
}

/** 段内字段值；RAG 段的值是「模式 → 字段值」的二级映射 */
type SectionValues = Record<string, unknown>;

/** 配置中心移动端（仅管理员）：单列表单 + 吸底操作栏 */
export default function ConfigMobile() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [schema, setSchema] = useState<Record<string, SectionMeta>>({});
  const [path, setPath] = useState<string>('');
  const [values, setValues] = useState<Record<string, SectionValues>>({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const initialRef = useRef<Record<string, SectionValues>>({});

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await configApi.get();
      const nextSchema = (data.schema || {}) as Record<string, SectionMeta>;
      setSchema(nextSchema);
      setPath((data.path as string) || '');
      const next: Record<string, SectionValues> = {};
      for (const key of Object.keys(nextSchema)) {
        if (key === 'rag') {
          const modes: SectionValues = {};
          const rag = (data.rag || {}) as Record<string, SectionValues>;
          for (const mode of Object.keys(rag)) modes[mode] = { ...(rag[mode] || {}) };
          next.rag = modes;
        } else {
          next[key] = { ...((data[key] || {}) as SectionValues) };
        }
      }
      setValues(next);
      initialRef.current = JSON.parse(JSON.stringify(next)) as Record<string, SectionValues>;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isAdmin) void load();
  }, [isAdmin, load]);

  const updateField = (section: string, key: string, value: unknown) => {
    setValues((prev) => ({
      ...prev,
      [section]: { ...(prev[section] || {}), [key]: value },
    }));
  };

  const updateChildField = (mode: string, key: string, value: unknown) => {
    setValues((prev) => ({
      ...prev,
      rag: {
        ...(prev.rag || {}),
        [mode]: { ...((prev.rag?.[mode] as SectionValues) || {}), [key]: value },
      },
    }));
  };

  const getChildValue = (section: string, mode: string, key: string): unknown => {
    const modeValues = values[section]?.[mode] as SectionValues | undefined;
    return modeValues?.[key];
  };

  const buildPatch = (): Record<string, unknown> => {
    const patch: Record<string, unknown> = {};
    const initial = initialRef.current;
    for (const section of Object.keys(initial)) {
      const current = values[section];
      const before = initial[section];
      if (section === 'rag') {
        const currentRag = (current || {}) as Record<string, SectionValues>;
        const beforeRag = (before || {}) as Record<string, SectionValues>;
        const ragPatch: Record<string, SectionValues> = {};
        for (const mode of Object.keys(currentRag)) {
          if (JSON.stringify(currentRag[mode]) !== JSON.stringify(beforeRag[mode])) {
            ragPatch[mode] = currentRag[mode];
          }
        }
        if (Object.keys(ragPatch).length > 0) patch.rag = ragPatch;
      } else if (JSON.stringify(current) !== JSON.stringify(before)) {
        patch[section] = current;
      }
    }
    return patch;
  };

  const handleSave = async () => {
    const patch = buildPatch();
    if (Object.keys(patch).length === 0) {
      message.info('没有需要保存的修改');
      return;
    }
    setSaving(true);
    try {
      await configApi.update(patch);
      initialRef.current = JSON.parse(JSON.stringify(values)) as Record<string, SectionValues>;
      message.success('保存成功，配置已即时生效');
    } catch {
      // 请求拦截器已提示错误
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    setResetting(true);
    try {
      await configApi.reset();
      await load();
      message.success('已恢复默认配置并即时生效');
    } catch {
      // 请求拦截器已提示错误
    } finally {
      setResetting(false);
    }
  };

  const renderField = (field: FieldMeta, value: unknown, onChange: (v: unknown) => void) => {
    switch (field.type) {
      case 'number':
        return (
          <InputNumber
            className={styles.control}
            min={field.min}
            max={field.max}
            step={field.step}
            value={(value as number | null | undefined) ?? undefined}
            onChange={onChange}
          />
        );
      case 'boolean':
        return (
          <Switch
            checked={Boolean(value)}
            checkedChildren="开"
            unCheckedChildren="关"
            onChange={onChange}
          />
        );
      case 'secret':
        return (
          <Input.Password
            allowClear
            className={styles.control}
            value={(value as string | null | undefined) ?? ''}
            placeholder="请输入密钥"
            onChange={(e) => onChange(e.target.value)}
          />
        );
      case 'text':
        return (
          <Input.TextArea
            rows={4}
            className={styles.control}
            value={(value as string | null | undefined) ?? ''}
            onChange={(e) => onChange(e.target.value)}
          />
        );
      case 'select': {
        const options = (field.options || []).map((opt) =>
          typeof opt === 'string' ? { label: opt, value: opt } : opt,
        );
        return (
          <Select
            className={styles.control}
            value={(value as string | number | null | undefined) ?? undefined}
            options={options}
            onChange={onChange}
          />
        );
      }
      default:
        return (
          <Input
            allowClear
            className={styles.control}
            value={(value as string | null | undefined) ?? ''}
            onChange={(e) => onChange(e.target.value)}
          />
        );
    }
  };

  if (!isAdmin) {
    return (
      <EmptyState
        title="无权限访问配置中心"
        description="配置中心仅对管理员开放，请使用管理员账号登录。"
      />
    );
  }

  return (
    <PageContainer
      title="配置中心"
      description={
        <>
          按分段调整模型 / 检索 / Token / 评测 / Agent 参数，保存后即时生效。
          {path ? <span className={styles.metaText}> 覆盖文件：{path}</span> : null}
        </>
      }
    >
      <div className={styles.page}>
        {loading ? (
          <SectionCard>
            <div className={styles.loadingWrap}>
              <Spin />
            </div>
          </SectionCard>
        ) : (
          Object.entries(schema).map(([sectionKey, meta]) => (
            <SectionCard
              key={sectionKey}
              title={meta.label}
              extra={<span className={styles.sectionKey}>{sectionKey}</span>}
            >
              {meta.fields.length > 0 && (
                <div className={styles.fieldGridSingle}>
                  {meta.fields.map((field) => (
                    <div className={styles.field} key={field.key}>
                      <span className={styles.fieldLabel}>{field.label}</span>
                      {renderField(field, values[sectionKey]?.[field.key], (v) =>
                        updateField(sectionKey, field.key, v),
                      )}
                    </div>
                  ))}
                </div>
              )}

              {meta.children && (
                <div className={styles.fieldGridSingle}>
                  {Object.entries(meta.children).map(([mode, child]) => (
                    <div className={styles.subCard} key={mode}>
                      <div className={styles.subCardTitle}>{child.label}</div>
                      <div className={styles.fieldGridSingle}>
                        {child.fields.map((field) => (
                          <div className={styles.field} key={field.key}>
                            <span className={styles.fieldLabel}>{field.label}</span>
                            {renderField(field, getChildValue(sectionKey, mode, field.key), (v) =>
                              updateChildField(mode, field.key, v),
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {meta.fields.length === 0 && !meta.children && (
                <Alert type="info" message="该分段暂无可配置项" showIcon />
              )}
            </SectionCard>
          ))
        )}

        {/* 移动端吸底操作栏 */}
        <div className={styles.actionBar}>
          <Popconfirm
            title="确定恢复默认配置？"
            description="将清空运行时覆盖文件，所有参数回到代码默认值"
            okText="恢复默认"
            okButtonProps={{ danger: true }}
            cancelText="取消"
            onConfirm={handleReset}
          >
            <Button danger icon={<ReloadOutlined />} loading={resetting}>
              恢复默认
            </Button>
          </Popconfirm>
          <Button type="primary" icon={<SaveOutlined />} loading={saving} onClick={handleSave}>
            保存修改
          </Button>
        </div>
      </div>
    </PageContainer>
  );
}
