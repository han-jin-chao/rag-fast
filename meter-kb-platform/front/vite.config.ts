import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Vite 配置：开发环境将 /api 代理到后端 8080 端口
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },
});