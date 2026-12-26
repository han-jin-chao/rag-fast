import type { ReactNode } from 'react';
import { Breadcrumb } from 'antd';
import styles from './ui.module.css';

interface PageContainerProps {
  /** 页面标题 */
  title: ReactNode;
  /** 标题下方说明，一句话讲清这个页面能做什么 */
  description?: ReactNode;
  /** 右上角主操作区（按钮组） */
  extra?: ReactNode;
  /** 面包屑，桌面端展示 */
  breadcrumb?: { label: string; href?: string }[];
  children: ReactNode;
  /** 内容区类名，供页面追加布局 */
  className?: string;
}

/**
 * 页面容器：统一的标题区 + 内容区节奏。
 * 所有页面必须用它包裹，禁止页面自己写标题样式。
 */
export default function PageContainer({
  title,
  description,
  extra,
  breadcrumb,
  children,
  className,
}: PageContainerProps) {
  return (
    <div className={className}>
      <div className={styles.pageHeader}>
        <div className={styles.pageHeaderMain}>
          {breadcrumb && breadcrumb.length > 0 ? (
            <div className={styles.pageBreadcrumb}>
              <Breadcrumb
                items={breadcrumb.map((item) => ({ title: item.label, href: item.href }))}
              />
            </div>
          ) : null}
          <h1 className={styles.pageTitle}>{title}</h1>
          {description ? <p className={styles.pageDescription}>{description}</p> : null}
        </div>
        {extra ? <div className={styles.pageExtra}>{extra}</div> : null}
      </div>
      {children}
    </div>
  );
}
