import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Card, Form, Input, message } from 'antd';
import {
  LockOutlined,
  RobotOutlined,
  SearchOutlined,
  ShoppingOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { authApi } from '../api';
import { useAuth } from '../context/AuthContext';

interface LoginForm {
  username: string;
  password: string;
}

const FEATURES = [
  { icon: <RobotOutlined />, title: '智能问答', desc: 'RAG 精准召回，答案可溯源' },
  { icon: <ShoppingOutlined />, title: '商品中心', desc: '型号 / 参数 / 报价 / 库存一站查询' },
  { icon: <SearchOutlined />, title: '知识检索', desc: '向量 + 关键词混合召回' },
  { icon: <ThunderboltOutlined />, title: '多 Agent 协作', desc: '售前 / 素材 / 考核 / 商品多角色编排' },
];

/** 登录失败文案：区分账号/跨域、网络错误与后端返回，避免暴露英文原始报错 */
function loginErrorMessage(err: unknown): string {
  const status = (err as { response?: { status?: number } } | null)?.response?.status;
  if (status === 401 || status === 403) {
    return '登录失败：账号或密码错误，或当前访问地址不在允许的跨域白名单内';
  }
  if (status) {
    const backendMsg = (err as { response?: { data?: { message?: unknown } } } | null)?.response?.data
      ?.message;
    return typeof backendMsg === 'string' && backendMsg ? backendMsg : '登录失败，请稍后重试';
  }
  // 无 HTTP 状态：可能是拦截器包装后的业务错误（保留后端文案），也可能是网络层失败
  const raw = (err as Error | null)?.message;
  if (
    raw &&
    raw !== 'Network Error' &&
    !raw.startsWith('Request failed with status code') &&
    !raw.startsWith('timeout of')
  ) {
    return raw;
  }
  return '网络错误，请检查服务是否启动';
}

/** 登录页：左侧品牌区 + 右侧登录表单 */
export default function Login() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [loading, setLoading] = useState(false);
  const [form] = Form.useForm<LoginForm>();

  const handleLogin = async (values: LoginForm) => {
    setLoading(true);
    try {
      const data = await authApi.login(values);
      login(data.token, data.user);
      message.success('登录成功');
      navigate('/dashboard', { replace: true });
    } catch (err) {
      message.error(loginErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-page login-split">
      {/* 品牌区 */}
      <div className="login-brand">
        <div className="login-brand-logo">
          <ThunderboltOutlined />
        </div>
        <div className="login-brand-title">智衡</div>
        <div className="login-brand-sub">电商 AI 中台 · Ecommerce AI</div>
        <p className="login-brand-desc">
          面向电商业务的智能问答与多 Agent 协作平台，融合商品数据、素材库、知识检索与销售质检，
          让每一次咨询与运营决策都精准、高效、可度量。
        </p>
        <div className="login-features">
          {FEATURES.map((f) => (
            <div className="login-feature" key={f.title}>
              <span className="login-feature-icon">{f.icon}</span>
              <div>
                <div className="login-feature-title">{f.title}</div>
                <div className="login-feature-desc">{f.desc}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="login-brand-foot">
          <ThunderboltOutlined />
          <span>Ecommerce AI Platform · RAG + Multi-Agent</span>
        </div>
      </div>

      {/* 表单区 */}
      <div className="login-form-wrap">
        <Card className="login-card">
          <div style={{ textAlign: 'center', marginBottom: 16 }}>
            <div style={{ fontSize: 22, fontWeight: 700, marginBottom: 4 }}>欢迎使用 智衡</div>
            <span style={{ color: '#8c8c8c' }}>登录以访问电商 AI 中台</span>
          </div>
          <Form form={form} onFinish={handleLogin} size="large">
            <Form.Item name="username" rules={[{ required: true, message: '请输入用户名' }]}>
              <Input prefix={<UserOutlined />} placeholder="用户名" />
            </Form.Item>
            <Form.Item name="password" rules={[{ required: true, message: '请输入密码' }]}>
              <Input.Password prefix={<LockOutlined />} placeholder="密码" />
            </Form.Item>
            <Button type="primary" htmlType="submit" block loading={loading}>
              登录
            </Button>
          </Form>
        </Card>
      </div>
    </div>
  );
}
