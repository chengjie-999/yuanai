import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // 部署基础路径：默认为 /，如有 CDN 或子路径可设环境变量 VITE_BASE
  base: process.env.VITE_BASE || '/',
  server: {
    port: 5173,
    proxy: {
      // 只代理 API 前缀——'/api' 会吞掉 SPA 路由 /api-docs（刷新时导航请求
      // 被转发到后端 → 401 {"detail":"未提供 token"}，2026-11-15 修复）
      '/api/v1': {
        target: process.env.VITE_API_TARGET || 'http://localhost:8000',
        changeOrigin: true,
        ws: true,
      },
    },
  },
  // E2E 稳定面（2026-12-12）：vite 7 dev 服务器在 slow 用例（真实 LLM/SSE
  // 流经代理）负载下间歇死亡（exit 127 零输出，三次复现，7/8 同签名、
  // vite 4 时代无此问题）——E2E 改跑 preview（静态产物，无 HMR/优化器
  // 面），与生产形态一致；preview 代理需独立配置（不继承 server.proxy）
  preview: {
    port: 4173,
    proxy: {
      '/api/v1': {
        target: process.env.VITE_API_TARGET || 'http://localhost:8000',
        changeOrigin: true,
        ws: true,
      },
    },
  },
  build: {
    // 生产构建时注入 API 基础路径（通过 import.meta.env.VITE_API_BASE）
    // 前端代码中使用相对路径 /api/v1，Nginx 反向代理处理路由
    outDir: 'dist',
    sourcemap: false,
    // T67-A2 vendor 分包：稳定库拆独立 chunk（改库不失效业务代码缓存；并行加载）
    rollupOptions: {
      output: {
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          'charts-vendor': ['recharts', 'mermaid', 'katex'],
          'editor-vendor': ['@uiw/react-codemirror', '@codemirror/autocomplete', '@codemirror/lang-markdown'],
          'markdown-vendor': ['react-markdown', 'remark-gfm', 'remark-math', 'rehype-katex'],
        },
      },
    },
  },
})
