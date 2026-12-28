// 涨跌停梯队 — 合并原「连板天梯」(/limit-up) 与「跌停梯队」(/limit-down)
// 设计:顶部一条情绪摘要(涨停/跌停/最高连板/炸板),下方分段切换,
// 两个分段各自保留原有的标签筛选、表格与分页状态(切回来不会丢)。
import { useState } from 'react'
import { PageHeader } from './Overview'
import type { ReportData } from '../data/loader'
import { useLive } from '../App'
import LimitUp from './LimitUp'
import LimitDown from './LimitDown'
import Surgery from './Surgery'
import { COLOR_DOWN, COLOR_TEXT, COLOR_UP } from '../utils/format'

type LadderTab = 'up' | 'down' | 'seal'

const SEG: Array<{ k: LadderTab; label: string }> = [
  { k: 'up', label: '连板天梯' },
  { k: 'down', label: '跌停梯队' },
  { k: 'seal', label: '封成比评分' },
]

export default function Ladder({
  data,
  initialTab = 'up',
}: {
  data: ReportData
  initialTab?: LadderTab
}) {
  const [tab, setTab] = useState<LadderTab>(initialTab)
  const idx = data.marketOverview
  const upN = data.limitUpStocks.length
  const downN = data.limitDownStocks.length
  // 封成比卡片:盘中实时层会覆盖静态快照,这里只用于侧栏/分段计数
  const sealN = data.surgery?.sealCards?.length || 0
  const maxBoard = data.limitUpStocks.reduce((m, s) => Math.max(m, s.consecutiveDays || 0), 0)
  const broken = idx.brokenLimitCount || 0
  const brokenRate = upN + broken > 0 ? Math.round((broken * 100) / (upN + broken)) : 0

  const stat = (label: string, value: string, color?: string) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <span style={{ fontSize: 11, color: '#86909C' }}>{label}</span>
      <span style={{ fontSize: 18, fontWeight: 700, color: color || COLOR_TEXT }}>{value}</span>
    </div>
  )

  return (
    <div>
      <PageHeader
        title="涨跌停梯队"
        tradeDateSlash={idx.tradeDateSlash}
        _originalTradeDate={idx.tradeDate}
        liveTag="收盘复盘数据"
        subtitle="情绪两端 · 连板/跌停梯队与封成比评分"
        lastUpdatedAt={useLive().fetchedAt}
      />

      {/* 情绪摘要:涨停与跌停必须一起看才知道今天强弱 */}
      <div
        style={{
          display: 'flex',
          gap: 28,
          flexWrap: 'wrap',
          background: '#fff',
          border: '1px solid #E5E7EB',
          borderRadius: 12,
          padding: '12px 18px',
          marginBottom: 14,
        }}>
        {stat('涨停', `${idx.limitUpCount ?? upN}`, COLOR_UP)}
        {stat('跌停', `${idx.limitDownCount ?? downN}`, COLOR_DOWN)}
        {stat('最高连板', maxBoard ? `${maxBoard} 板` : '-')}
        {stat('炸板', `${broken}`, broken ? COLOR_DOWN : undefined)}
        {stat('炸板率', `${brokenRate}%`)}
      </div>

      {/* 分段切换 */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        {SEG.map((s) => {
          const active = tab === s.k
          const n = s.k === 'up' ? upN : s.k === 'down' ? downN : sealN
          return (
            <button
              key={s.k}
              onClick={() => setTab(s.k)}
              style={{
                padding: '6px 16px',
                fontSize: 13,
                fontWeight: active ? 600 : 400,
                color: active ? '#fff' : '#4E5969',
                background: active ? '#111827' : '#fff',
                border: `1px solid ${active ? '#111827' : '#E5E6EB'}`,
                borderRadius: 16,
                cursor: 'pointer',
              }}>
              {s.label} {n}
            </button>
          )
        })}
      </div>

      {/* 各分段独立挂载:标签筛选/分页状态互不影响 */}
      {tab === 'up' && <LimitUp data={data} embedded />}
      {tab === 'down' && <LimitDown data={data} embedded />}
      {tab === 'seal' && <Surgery data={data} embedded />}
    </div>
  )
}
