import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Button, Result } from 'antd';

interface Props {
  children: ReactNode;
  /** 出错后重置的回调（通常用于重新加载当前页） */
  onReset?: () => void;
}

interface State {
  error: Error | null;
}

/**
 * 页面级错误边界。
 *
 * 目的：任一页面渲染异常时只降级当前页面，不再让整棵 React 树卸载成白屏。
 * 注意：错误边界只能捕获渲染期错误，事件回调与异步请求里的异常仍需各自 try/catch。
 */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // 保留现场到控制台，便于定位是哪个页面崩了
    console.error('[ErrorBoundary] 页面渲染失败', error, info.componentStack);
  }

  private handleReset = () => {
    this.setState({ error: null });
    this.props.onReset?.();
  };

  render() {
    if (!this.state.error) {
      return this.props.children;
    }

    return (
      <Result
        status="error"
        title="页面加载失败"
        subTitle={this.state.error.message || '未知错误，请刷新后重试'}
        extra={
          <Button type="primary" onClick={this.handleReset}>
            重新加载
          </Button>
        }
      />
    );
  }
}
