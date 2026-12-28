// echarts 按需引入封装
// 原来 7 处都直接 `import ReactECharts from 'echarts-for-react'`,会把完整 echarts(约 1.1MB)
// 打进首屏;站点实际只用到 line / bar / treemap 三种图 + tooltip/grid/legend/dataZoom/markPoint,
// 这里按需注册后首屏可少传约 700KB —— 弱网下「打开慢、白屏」的主因之一就是首屏资源过重。
import * as echarts from 'echarts/core'
import { BarChart, LineChart, TreemapChart } from 'echarts/charts'
import {
  AxisPointerComponent,
  DataZoomComponent,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  MarkPointComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
// 必须用 esm/ 下的版本:lib/core 是 CommonJS(导出 { default: 组件 }),
// ESM 下 import 会拿到整个 module 对象而不是组件 → React 报 error #130、整站白屏
import ReactEChartsCore from 'echarts-for-react/esm/core'

echarts.use([
  BarChart,
  LineChart,
  TreemapChart,
  AxisPointerComponent,
  DataZoomComponent,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  MarkPointComponent,
  TitleComponent,
  TooltipComponent,
  CanvasRenderer,
])

// 给 useEchartsResize 用:遍历页面上所有实例触发 resize。
// 原来那里是 `import('echarts')` 动态拉完整包(1.1MB),现在复用已按需注册的这份,不再额外下载
export function resizeAllCharts() {
  document.querySelectorAll('div[_echarts_instance_]').forEach((el) => {
    const inst = echarts.getInstanceByDom(el as HTMLElement)
    if (inst) inst.resize()
  })
}

// props 原样透传(option / style / notMerge / lazyUpdate),调用方无需改动写法
export default function EChart({ option, style, notMerge, lazyUpdate }: any) {
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={option}
      style={style}
      notMerge={notMerge}
      lazyUpdate={lazyUpdate}
    />
  )
}
