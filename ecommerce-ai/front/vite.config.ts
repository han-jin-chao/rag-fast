import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Vite 配置：开发环境将 /api 代理到后端 8081，/ai 代理到 AI 服务 8002（可视化看板直连）
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: 'http://localhost:8081',
        changeOrigin: true,
      },
      '/ai': {
        target: 'http://localhost:8002',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/ai/, ''),
      },
    },
  },
});
