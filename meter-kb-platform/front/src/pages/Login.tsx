import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Card, Form, Input, Tabs, Typography, message } from 'antd';
import {
  ApartmentOutlined,
  ApiOutlined,
  BulbOutlined,
  ExperimentOutlined,
  LockOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { authApi } from '../api';
import { loginErrorMessage } from '../api/request';
import { useAuth } from '../context/AuthContext';

interface LoginForm {
  username: string;
  password: string;
}

interface RegisterForm {
  username: string;
  password: string;
  confirm: string;
  nickname: string;
}

const FEATURES = [
  { icon: <RobotOutlined />, title: '智能问答', desc: 'RAG 精准召回 + 联网兜底，答案可溯源' },
  { icon: <SearchOutlined />, title: '混合检索', desc: '向量 + 关键词 + 重排，召回质量可量化' },
  { icon: <ExperimentOutlined />, title: '评测质控', desc: 'RAGAS 全链路指标，评测方案一键执行' },
  { icon: <ApartmentOutlined />, title: '多 Agent 协作', desc: '技能编排与 MCP 工具按需调度' },
  { icon: <SafetyCertificateOutlined />, title: '企业级安全', desc: '权限分级、配额计量、全量审计' },
  { icon: <ApiOutlined />, title: '开放集成', desc: '标准 API 与 MCP 协议，快速接入业务' },
];

/** 登录页：左侧品牌区 + 右侧登录/注册表单 */
export default function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [activeTab, setActiveTab] = useState('login');
  const [loading, setLoading] = useState(false);
  const [loginForm] = Form.useForm<LoginForm>();
  const [registerForm] = Form.useForm<RegisterForm>();

  // 登录：保存 token 与用户信息后进入默认页
  const handleLogin = async (values: LoginForm) => {
    setLoading(true);
    try {
      const data = await authApi.login(values);
      login(data.token, data.user);
      message.success('登录成功');
      navigate('/chat', { replace: true });
    } catch (err) {
      // 登录失败统一提示（拦截器对登录接口不再重复 toast）
      message.error(loginErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  // 注册：成功后切回登录 Tab
  const handleRegister = async (values: RegisterForm) => {
    setLoading(true);
    try {
      await authApi.register({
        username: values.username,
        password: values.password,
        nickname: values.nickname,
      });
      message.success('注册成功，请登录');
      loginForm.setFieldValue('username', values.username);
      setActiveTab('login');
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
        <div className="login-brand-sub">企业知识中枢 · KnowledgeCore</div>
        <p className="login-brand-desc">
          面向企业核心知识资产的智能检索与问答平台，以 RAG 为核心，融合混合召回、评测质控与多 Agent 协作，
          让每一次问答都精准、可量化、可溯源。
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
          <BulbOutlined />
          <span>Enterprise Knowledge Core · RAG Platform</span>
        </div>
      </div>

      {/* 表单区 */}
      <div className="login-form-wrap">
        <Card className="login-card">
          <div style={{ textAlign: 'center', marginBottom: 16 }}>
            <Typography.Title level={4} style={{ marginTop: 8, marginBottom: 4 }}>
              欢迎使用 智衡
            </Typography.Title>
            <Typography.Text type="secondary">
              登录以访问你的企业知识空间
            </Typography.Text>
          </div>
          <Tabs
            activeKey={activeTab}
            onChange={setActiveTab}
            centered
            items={[
              {
                key: 'login',
                label: '登录',
                children: (
                  <Form form={loginForm} onFinish={handleLogin} size="large">
                    <Form.Item
                      name="username"
                      rules={[{ required: true, message: '请输入用户名' }]}
                    >
                      <Input prefix={<UserOutlined />} placeholder="用户名" />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      rules={[{ required: true, message: '请输入密码' }]}
                    >
                      <Input.Password prefix={<LockOutlined />} placeholder="密码" />
                    </Form.Item>
                    <Button type="primary" htmlType="submit" block loading={loading}>
                      登录
                    </Button>
                  </Form>
                ),
              },
              {
                key: 'register',
                label: '注册',
                children: (
                  <Form form={registerForm} onFinish={handleRegister} size="large">
                    <Form.Item
                      name="username"
                      rules={[
                        { required: true, message: '请输入用户名' },
                        { min: 3, max: 32, message: '用户名长度 3-32 位' },
                      ]}
                    >
                      <Input prefix={<UserOutlined />} placeholder="用户名" />
                    </Form.Item>
                    <Form.Item
                      name="nickname"
                      rules={[{ required: true, message: '请输入昵称' }]}
                    >
                      <Input placeholder="昵称" />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      rules={[
                        { required: true, message: '请输入密码' },
                        { min: 6, message: '密码至少 6 位' },
                      ]}
                    >
                      <Input.Password prefix={<LockOutlined />} placeholder="密码" />
                    </Form.Item>
                    <Form.Item
                      name="confirm"
                      dependencies={['password']}
                      rules={[
                        { required: true, message: '请确认密码' },
                        ({ getFieldValue }) => ({
                          validator(_, value) {
                            if (!value || getFieldValue('password') === value) {
                              return Promise.resolve();
                            }
                            return Promise.reject(new Error('两次输入的密码不一致'));
                          },
                        }),
                      ]}
                    >
                      <Input.Password prefix={<LockOutlined />} placeholder="确认密码" />
                    </Form.Item>
                    <Button type="primary" htmlType="submit" block loading={loading}>
                      注册
                    </Button>
                  </Form>
                ),
              },
            ]}
          />
        </Card>
      </div>
    </div>
  );
}
