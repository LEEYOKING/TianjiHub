import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// v2.0.7ff:Vite 代码分割
// 1. echarts-vendor: 已按需注册(见 src/components/EChart.tsx),多个页面共用、体积最大且很少变动
// 2. vendor: 其余 node_modules(react / antd 等)全部合成一个
// 为什么不再细分 antd:弱网下"每个请求都可能失败",请求数比体积更要命 ——
// 之前自动拆分把 antd 打散成 8+ 个小 chunk,首屏全部成功的概率被稀释到接近 0
export default defineConfig({
  plugins: [react()],
  build: {
    chunkSizeWarningLimit: 1200,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('echarts')) return 'echarts-vendor'
          return 'vendor'
        },
      },
    },
  },
})
