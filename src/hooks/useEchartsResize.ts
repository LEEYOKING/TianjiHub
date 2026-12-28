import { useEffect } from 'react'
import { resizeAllCharts } from '../components/EChart'

// v2.0.7fh:全局 window resize 监听 — 触发所有 echarts 实例 resize
// — user 反馈 #7:浏览器宽度从移动端拉到 PC 端时,6 个图表未拉宽
// — 根因:echarts-for-react lazyUpdate 不会自动 resize
// — 修法:resize 事件 dispatch echartsInstance.resize() (100ms debounce 避免抖动)
// 2026-12-28:原来这里用 `import('echarts')` 动态拉完整 echarts(1.1MB),
// 与 EChart.tsx 的按需注册重复;改为复用同一份实例,避免额外下载
export function useEchartsResize() {
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null
    const onResize = () => {
      if (timer) clearTimeout(timer)
      timer = setTimeout(() => {
        resizeAllCharts()
        // 兜底:window.dispatchEvent 让 echarts-for-react 内部也响应
        window.dispatchEvent(new Event('echarts:resize'))
      }, 100)
    }
    window.addEventListener('resize', onResize)
    // 初始挂载时也触发一次(避免初次进入宽度变化)
    onResize()
    return () => {
      window.removeEventListener('resize', onResize)
      if (timer) clearTimeout(timer)
    }
  }, [])
}
