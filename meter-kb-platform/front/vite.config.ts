import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Vite 配置：开发环境将 /api 代理到后端 8080，/ai 代理到 AI 服务 8001（可视化看板直连）
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
      '/ai': {
        target: 'http://localhost:8001',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/ai/, ''),
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        // vendor 拆分：echarts 只有看板页用，单独拆出后首屏不用再下载
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
          antd: ['antd', '@ant-design/icons'],
          echarts: ['echarts', 'echarts-for-react'],
        },
      },
    },
  },
});
