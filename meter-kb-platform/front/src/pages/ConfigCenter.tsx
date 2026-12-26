import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  InputNumber,
  Popconfirm,
  Row,
  Select,
  Space,
  Spin,
  Switch,
  Typography,
  message,
} from 'antd';
import { ReloadOutlined, SaveOutlined } from '@ant-design/icons';
import { configApi } from '../api';
import { useAuth } from '../context/AuthContext';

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

type SectionValues = Record<string, any>;

/** 配置中心（仅管理员）：按 schema 分段渲染表单，只提交被修改过的段 */
export default function ConfigCenter() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [schema, setSchema] = useState<Record<string, SectionMeta>>({});
  const [path, setPath] = useState<string>('');
  const [values, setValues] = useState<Record<string, SectionValues>>({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  // 初始快照：用于 diff 出真正被修改的段
  const initialRef = useRef<Record<string, SectionValues>>({});

  /** 拉取配置并初始化表单值与快照 */
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await configApi.get();
      const nextSchema = (data.schema || {}) as Record<string, SectionMeta>;
      setSchema(nextSchema);
      setPath(data.path || '');
      const next: Record<string, SectionValues> = {};
      for (const key of Object.keys(nextSchema)) {
        if (key === 'rag') {
          const modes: SectionValues = {};
          const rag = (data.rag || {}) as Record<string, Record<string, any>>;
          for (const mode of Object.keys(rag)) modes[mode] = { ...(rag[mode] || {}) };
          next.rag = modes;
        } else {
          next[key] = { ...((data as Record<string, any>)[key] || {}) };
        }
      }
      setValues(next);
      initialRef.current = JSON.parse(JSON.stringify(next));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  /** 更新普通段的某个字段 */
  const updateField = (section: string, key: string, value: unknown) => {
    setValues((prev) => ({
      ...prev,
      [section]: { ...(prev[section] || {}), [key]: value },
    }));
  };

  /** 更新 RAG 子段（fast / deep）的某个字段 */
  const updateChildField = (mode: string, key: string, value: unknown) => {
    setValues((prev) => ({
      ...prev,
      rag: {
        ...(prev.rag || {}),
        [mode]: { ...(prev.rag?.[mode] || {}), [key]: value },
      },
    }));
  };

  /** 按初始快照 diff，只保留被修改过的段；RAG 段细化到子模式 */
  const buildPatch = (): Record<string, any> => {
    const patch: Record<string, any> = {};
    const initial = initialRef.current;
    for (const section of Object.keys(initial)) {
      const current = values[section];
      const before = initial[section];
      if (section === 'rag') {
        const ragPatch: Record<string, any> = {};
        for (const mode of Object.keys(current || {})) {
          if (JSON.stringify(current[mode]) !== JSON.stringify(before?.[mode])) {
            ragPatch[mode] = current[mode];
          }
        }
        if (Object.keys(ragPatch).length > 0) patch.rag = ragPatch;
      } else if (JSON.stringify(current) !== JSON.stringify(before)) {
        patch[section] = current;
      }
    }
    return patch;
  };

  /** 保存修改 */
  const handleSave = async () => {
    const patch = buildPatch();
    if (Object.keys(patch).length === 0) {
      message.info('没有需要保存的修改');
      return;
    }
    setSaving(true);
    try {
      await configApi.update(patch);
      initialRef.current = JSON.parse(JSON.stringify(values));
      message.success('保存成功，配置已即时生效');
    } catch {
      // 请求拦截器已提示错误
    } finally {
      setSaving(false);
    }
  };

  /** 恢复默认（清空运行时覆盖文件） */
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

  /** 渲染单个字段控件 */
  const renderField = (field: FieldMeta, value: unknown, onChange: (v: unknown) => void) => {
    switch (field.type) {
      case 'number':
        return (
          <InputNumber
            style={{ width: '100%' }}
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
            value={(value as string | null | undefined) ?? ''}
            placeholder="请输入密钥"
            onChange={(e) => onChange(e.target.value)}
          />
        );
      case 'text':
        return (
          <Input.TextArea
            rows={4}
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
            style={{ width: '100%' }}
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
            value={(value as string | null | undefined) ?? ''}
            onChange={(e) => onChange(e.target.value)}
          />
        );
    }
  };

  if (!isAdmin) {
    return <Empty description="无权限访问配置中心（仅管理员）" style={{ marginTop: 80 }} />;
  }

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">配置中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            按分段调整模型 / 检索 / Token / 评测 / Agent 参数，保存后进程内热更新、即时生效。
            {path ? ` 覆盖文件：${path}` : ''}
          </Typography.Text>
          <Space style={{ marginTop: 8 }}>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              loading={saving}
              onClick={handleSave}
            >
              保存修改
            </Button>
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
          </Space>
        </Space>
      </Card>

      {loading ? (
        <Card>
          <Spin style={{ width: '100%', padding: '40px 0' }} />
        </Card>
      ) : (
        Object.entries(schema).map(([sectionKey, meta]) => (
          <Card
            key={sectionKey}
            className="enterprise-card"
            title={meta.label}
            extra={<Typography.Text type="secondary">{sectionKey}</Typography.Text>}
          >
            {meta.fields.length > 0 && (
              <Row gutter={[16, 4]}>
                {meta.fields.map((field) => (
                  <Col xs={24} sm={12} lg={8} key={field.key}>
                    <div style={{ marginBottom: 12 }}>
                      <Typography.Text style={{ fontSize: 13 }}>
                        {field.label}
                      </Typography.Text>
                      <div style={{ marginTop: 4 }}>
                        {renderField(
                          field,
                          values[sectionKey]?.[field.key],
                          (v) => updateField(sectionKey, field.key, v),
                        )}
                      </div>
                    </div>
                  </Col>
                ))}
              </Row>
            )}

            {meta.children && (
              <Row gutter={16}>
                {Object.entries(meta.children).map(([mode, child]) => (
                  <Col xs={24} lg={12} key={mode}>
                    <Card size="small" type="inner" title={child.label}>
                      <Row gutter={[16, 4]}>
                        {child.fields.map((field) => (
                          <Col xs={24} sm={12} key={field.key}>
                            <div style={{ marginBottom: 12 }}>
                              <Typography.Text style={{ fontSize: 13 }}>
                                {field.label}
                              </Typography.Text>
                              <div style={{ marginTop: 4 }}>
                                {renderField(
                                  field,
                                  values[sectionKey]?.[mode]?.[field.key],
                                  (v) => updateChildField(mode, field.key, v),
                                )}
                              </div>
                            </div>
                          </Col>
                        ))}
                      </Row>
                    </Card>
                  </Col>
                ))}
              </Row>
            )}

            {meta.fields.length === 0 && !meta.children && (
              <Alert type="info" message="该分段暂无可配置项" showIcon />
            )}
          </Card>
        ))
      )}
    </Space>
  );
}
