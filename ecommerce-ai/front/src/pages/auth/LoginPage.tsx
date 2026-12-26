import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Card, Form, Input, Tabs, Typography, message } from 'antd';
import {
  LockOutlined,
  RobotOutlined,
  ShoppingOutlined,
  ThunderboltOutlined,
  TrophyOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { authApi } from '../../api';
import { loginErrorMessage } from '../../lib/http';
import { useAuth } from '../../context/AuthContext';
import { brandInfo } from '../../theme/themes';
import { useIsMobile } from '../../theme/responsive';
import styles from './login.module.css';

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
  { icon: <ShoppingOutlined />, title: '商品与素材', desc: '商品中心与 AI 素材库，内容生产一站式' },
  { icon: <RobotOutlined />, title: 'Agent 协作', desc: '多 Agent 编排，线索到成单自动流转' },
  { icon: <TrophyOutlined />, title: '销售考核', desc: '过程指标可量化，业绩归因可追踪' },
];

/** 登录页：桌面左右分栏，移动端上下堆叠 */
export default function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const isMobile = useIsMobile();
  const [activeTab, setActiveTab] = useState('login');
  const [loading, setLoading] = useState(false);
  const [loginForm] = Form.useForm<LoginForm>();
  const [registerForm] = Form.useForm<RegisterForm>();

  const handleLogin = async (values: LoginForm) => {
    setLoading(true);
    try {
      const data = await authApi.login(values);
      login(data.token, data.user);
      message.success('登录成功');
      // 手机登录直接进移动端页面树，避免先落桌面布局再被弹回
      navigate(isMobile ? '/m/dashboard' : '/dashboard', { replace: true });
    } catch (err) {
      message.error(loginErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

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
    <div className={styles.page}>
      <aside className={styles.brandPanel}>
        <div className={styles.brandTop}>
          <div className={styles.logo}>
            <ThunderboltOutlined />
          </div>
          <div>
            <div className={styles.brandName}>{brandInfo.name}</div>
            <div className={styles.brandProduct}>{brandInfo.product}</div>
          </div>
        </div>
        <div className={styles.brandBody}>
          <h1 className={styles.brandTitle}>{brandInfo.slogan}</h1>
          <div className={styles.features}>
            {FEATURES.map((feature) => (
              <div key={feature.title} className={styles.feature}>
                <span className={styles.featureIcon}>{feature.icon}</span>
                <div>
                  <div className={styles.featureTitle}>{feature.title}</div>
                  <div className={styles.featureDesc}>{feature.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className={styles.brandFoot}>Industrial Sales AI · Copilot Platform</div>
      </aside>

      <main className={styles.formPanel}>
        <Card className={styles.card}>
          <div className={styles.cardHeader}>
            <Typography.Title level={4} className={styles.cardTitle}>
              欢迎使用 {brandInfo.name}
            </Typography.Title>
            <Typography.Text type="secondary">登录以访问你的销售工作台</Typography.Text>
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
                  <Form form={loginForm} onFinish={handleLogin} size="large" layout="vertical">
                    <Form.Item
                      name="username"
                      label="用户名"
                      rules={[{ required: true, message: '请输入用户名' }]}
                    >
                      <Input
                        prefix={<UserOutlined />}
                        placeholder="请输入用户名"
                        autoComplete="username"
                      />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      label="密码"
                      rules={[{ required: true, message: '请输入密码' }]}
                    >
                      <Input.Password
                        prefix={<LockOutlined />}
                        placeholder="请输入密码"
                        autoComplete="current-password"
                      />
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
                  <Form form={registerForm} onFinish={handleRegister} size="large" layout="vertical">
                    <Form.Item
                      name="username"
                      label="用户名"
                      rules={[
                        { required: true, message: '请输入用户名' },
                        { min: 3, max: 32, message: '用户名长度 3-32 位' },
                      ]}
                    >
                      <Input prefix={<UserOutlined />} placeholder="请输入用户名" />
                    </Form.Item>
                    <Form.Item
                      name="nickname"
                      label="昵称"
                      rules={[{ required: true, message: '请输入昵称' }]}
                    >
                      <Input placeholder="请输入昵称" />
                    </Form.Item>
                    <Form.Item
                      name="password"
                      label="密码"
                      rules={[
                        { required: true, message: '请输入密码' },
                        { min: 6, message: '密码至少 6 位' },
                      ]}
                    >
                      <Input.Password prefix={<LockOutlined />} placeholder="请输入密码" />
                    </Form.Item>
                    <Form.Item
                      name="confirm"
                      label="确认密码"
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
                      <Input.Password prefix={<LockOutlined />} placeholder="请再次输入密码" />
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
      </main>
    </div>
  );
}
