import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Drawer,
  Input,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  PlayCircleOutlined,
  ReloadOutlined,
  StopOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { skillRunStream, skillsApi, type SkillItem } from '../api/skills';
import { useAuth } from '../context/AuthContext';

const STATUS_COLOR: Record<string, string> = {
  active: 'green',
  draft: 'blue',
  deprecated: 'orange',
  disabled: 'default',
};

/** 企业级技能中心：技能目录、详情、启停、热加载与在线运行 */
export default function SkillsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [errors, setErrors] = useState<Array<{ path: string; error: string }>>([]);
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<SkillItem | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [runSkill, setRunSkill] = useState<SkillItem | null>(null);
  const [runInputs, setRunInputs] = useState<Record<string, string>>({});
  const [runReport, setRunReport] = useState('');
  const [running, setRunning] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await skillsApi.list();
      setSkills(res.items || []);
      setErrors(res.errors || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleReload = async () => {
    const res = await skillsApi.reload();
    message.success(`已热加载 ${res.total} 个技能，其中启用 ${res.active} 个`);
    await load();
  };

  const handleToggle = async (skill: SkillItem) => {
    const next = skill.status === 'active' ? 'disabled' : 'active';
    await skillsApi.setStatus(skill.id, next);
    message.success(next === 'active' ? '已启用' : '已停用');
    await load();
  };

  const openDetail = async (skill: SkillItem) => {
    const data = await skillsApi.detail(skill.id);
    setDetail(data);
    setDetailOpen(true);
  };

  const openRun = (skill: SkillItem) => {
    const initial: Record<string, string> = {};
    (skill.inputs || []).forEach((spec) => {
      initial[spec.name] = '';
    });
    setRunInputs(initial);
    setRunReport('');
    setConfirmed(false);
    setRunSkill(skill);
  };

  const handleRun = async () => {
    if (!runSkill || running) return;
    for (const spec of runSkill.inputs || []) {
      if (spec.required && !(runInputs[spec.name] || '').trim()) {
        message.warning(`请填写：${spec.label || spec.description || spec.name}`);
        return;
      }
    }
    if (runSkill.human_review?.required && !confirmed) {
      message.warning('请先勾选人工确认，再运行该高风险技能');
      return;
    }
    setRunning(true);
    setRunReport('');
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await skillRunStream(
        runSkill.id,
        runInputs,
        (evt) => {
          if (evt.type === 'delta' && evt.content) {
            setRunReport((prev) => prev + evt.content);
          } else if (evt.type === 'error') {
            message.error(evt.message || '技能执行失败');
          }
        },
        controller.signal,
        confirmed,
      );
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        message.error((e as Error).message || '技能执行失败');
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const columns: ColumnsType<SkillItem> = [
    {
      title: '技能',
      key: 'name',
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <span style={{ fontWeight: 600 }}>{r.name}</span>
          <Typography.Text type="secondary">
            {r.id} · v{r.version}
          </Typography.Text>
        </Space>
      ),
    },
    { title: '分类', dataIndex: 'category', width: 110 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 95,
      render: (status: string) => (
        <Tag color={STATUS_COLOR[status] || 'default'}>{status}</Tag>
      ),
    },
    { title: '负责人', dataIndex: 'owner', width: 100 },
    {
      title: '治理',
      key: 'governance',
      width: 150,
      render: (_, r) => (
        <Space size={2} wrap>
          {r.human_review?.required && <Tag color="red">人工确认</Tag>}
          {((r.permissions?.roles?.length ?? 0) > 0 ||
            (r.permissions?.departments?.length ?? 0) > 0) && (
            <Tag color="purple">授权可见</Tag>
          )}
          {r.valid_until && <Tag>至 {r.valid_until}</Tag>}
          {r.usable === false && <Tag color="default">无权限/失效</Tag>}
        </Space>
      ),
    },
    {
      title: '触发场景',
      dataIndex: 'triggers',
      render: (triggers: string[]) => (
        <Space size={4} wrap>
          {(triggers || []).map((t) => (
            <Tag key={t}>{t}</Tag>
          ))}
        </Space>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 230,
      render: (_, r) => (
        <Space size={4}>
          <Button
            size="small"
            type="primary"
            icon={<PlayCircleOutlined />}
            disabled={r.status !== 'active' || r.usable === false}
            title={r.usable === false ? r.access_reason : undefined}
            onClick={() => openRun(r)}
          >
            运行
          </Button>
          <Button size="small" onClick={() => openDetail(r)}>
            详情
          </Button>
          {isAdmin && (
            <Button size="small" onClick={() => handleToggle(r)}>
              {r.status === 'active' ? '停用' : '启用'}
            </Button>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Card size="small" title="技能是怎么生效的">
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Typography.Text style={{ fontSize: 13 }}>
            <Tag color="green">对话自动命中</Tag>
            在「对话」中提问命中某技能的触发词且技能已启用时，会自动加载该技能的提示词与工具白名单，
            回答上方显示「已加载技能：xxx」标签。标记为需人工确认的技能在普通对话中会被阻止，并引导到本页面确认执行。
          </Typography.Text>
          <Typography.Text style={{ fontSize: 13 }}>
            <Tag color="geekblue">投标合规审核</Tag>
            左侧「投标合规审核」使用《投标文件合规审核》技能的版本化提示词与字数上限，报告上方会显示技能标识。
          </Typography.Text>
          <Typography.Text style={{ fontSize: 13 }}>
            <Tag color="cyan">本页面「运行」</Tag>
            对单个技能做完整运行时试跑（提示词 + 工具白名单 + 人工确认），用于验证技能效果，不影响正式链路。
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            工具白名单：技能只能调用白名单内工具；启用 load_skill 时可按需动态加载其它已启用技能。
          </Typography.Text>
        </Space>
      </Card>

      <Card
        title="技能中心"
        extra={
          <Space>
            <Button
              icon={<SyncOutlined />}
              onClick={handleReload}
              disabled={!isAdmin}
            >
              热加载技能
            </Button>
            <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
              刷新
            </Button>
          </Space>
        }
      >
        <Typography.Paragraph type="secondary">
          企业级 Skill：每个技能包含版本、负责人、触发词、输入契约、知识库检索配置、可用工具白名单、长度限制与变更日志。支持目录热加载、启停、在线运行和审计日志。
        </Typography.Paragraph>
        {errors.length > 0 && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message="部分技能清单校验未通过"
            description={errors.map((e) => `${e.path}: ${e.error}`).join('；')}
          />
        )}
        <Table
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={skills}
          pagination={false}
        />
      </Card>

      <Drawer
        title={detail ? `${detail.name}（${detail.id} v${detail.version}）` : '技能详情'}
        width={760}
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
      >
        {detail && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Typography.Text>{detail.description}</Typography.Text>
            <Space wrap>
              <Tag color={STATUS_COLOR[detail.status]}>{detail.status}</Tag>
              <Tag>{detail.category}</Tag>
              <Tag>{detail.owner || '未指定负责人'}</Tag>
              {detail.checksum && <Tag>校验码 {detail.checksum}</Tag>}
            </Space>
            <div>
              <Typography.Text strong>触发场景：</Typography.Text>
              {(detail.triggers || []).join('、')}
            </div>
            <div>
              <Typography.Text strong>可用工具：</Typography.Text>
              {(detail.allowed_tools || []).join('、') || '无'}
            </div>
            <div>
              <Typography.Text strong>权限：</Typography.Text>
              角色 {detail.permissions?.roles?.length ? detail.permissions.roles.join('、') : '不限'}
              ；部门 {detail.permissions?.departments?.length ? detail.permissions.departments.join('、') : '不限'}
            </div>
            <div>
              <Typography.Text strong>有效期：</Typography.Text>
              {detail.valid_from || '不限'} 至 {detail.valid_until || '不限'}
            </div>
            <div>
              <Typography.Text strong>人工确认：</Typography.Text>
              {detail.human_review?.required
                ? `需要，确认角色：${(detail.human_review.approver_roles || ['ADMIN']).join('、')}`
                : '不需要'}
            </div>
            <div>
              <Typography.Text strong>失败回退：</Typography.Text>
              {detail.fallback?.strategy || 'message'}
            </div>
            <div>
              <Typography.Text strong>输入契约：</Typography.Text>
              {(detail.inputs || []).map((s) => (
                <div key={s.name}>
                  - {s.name}（{s.label || s.description || ''}
                  ，{s.required ? '必填' : '可选'}）
                </div>
              ))}
            </div>
            <div>
              <Typography.Text strong>操作规范（Prompt）：</Typography.Text>
              <div className="markdown-body" style={{ marginTop: 8 }}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {detail.prompt || ''}
                </ReactMarkdown>
              </div>
            </div>
          </Space>
        )}
      </Drawer>

      <Modal
        title={runSkill ? `运行技能：${runSkill.name}` : '运行技能'}
        open={!!runSkill}
        width={800}
        onCancel={() => {
          abortRef.current?.abort();
          setRunSkill(null);
        }}
        footer={
          <Space>
            {running && (
              <Button icon={<StopOutlined />} onClick={() => abortRef.current?.abort()}>
                停止
              </Button>
            )}
            <Button onClick={() => setRunSkill(null)} disabled={running}>
              关闭
            </Button>
            <Button type="primary" loading={running} onClick={handleRun}>
              运行
            </Button>
          </Space>
        }
      >
        {runSkill && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            {runSkill.usable === false && (
              <Alert type="error" showIcon message={runSkill.access_reason || '当前用户无权使用该技能'} />
            )}
            {runSkill.human_review?.required && (
              <Alert
                type="warning"
                showIcon
                message="高风险技能：需人工确认"
                description={`运行将写入确认审计；允许确认的角色：${(runSkill.human_review.approver_roles || ['ADMIN']).join('、')}`}
              />
            )}
            {(runSkill.inputs || []).map((spec) => (
              <div key={spec.name}>
                <Typography.Text strong>
                  {spec.label || spec.name}
                  {spec.required ? ' *' : ''}
                </Typography.Text>
                <Input.TextArea
                  rows={spec.name === 'document_text' || spec.name === 'data' ? 5 : 2}
                  style={{ marginTop: 4 }}
                  placeholder={spec.description || ''}
                  value={runInputs[spec.name] || ''}
                  disabled={running}
                  onChange={(e) =>
                    setRunInputs((prev) => ({
                      ...prev,
                      [spec.name]: e.target.value,
                    }))
                  }
                />
              </div>
            ))}
            {runSkill.human_review?.required && (
              <Checkbox
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
                disabled={running}
              >
                我已核对输入资料与风险提示，确认按该技能流程处理
              </Checkbox>
            )}
            {(runReport || running) && (
              <Card size="small" title="执行结果">
                {runReport ? (
                  <div className="markdown-body">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {runReport}
                    </ReactMarkdown>
                  </div>
                ) : (
                  <Typography.Text type="secondary">正在执行…</Typography.Text>
                )}
              </Card>
            )}
          </Space>
        )}
      </Modal>
    </div>
  );
}
