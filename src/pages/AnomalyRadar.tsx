// 异动雷达 — 合并原「放量突破」「突破前高」「低位放量」三个页面
// 三个形态本来就是同一个组件(AnomalyStock)的三套配置,这里用信号卡做筛选器。
import { useState } from 'react'
import { PageHeader } from './Overview'
import type { ReportData } from '../data/loader'
import { useLive } from '../App'
import AnomalyStock from './AnomalyStock'
import { COLOR_TEXT } from '../utils/format'

type AnomalyType = 'breakout' | 'high-break' | 'low-position'

export default function AnomalyRadar({
  data,
  initialType = 'breakout',
}: {
  data: ReportData
  initialType?: AnomalyType
}) {
  const [type, setType] = useState<AnomalyType>(initialType)
  const idx = data.marketOverview

  const cards: Array<{ k: AnomalyType; label: string; desc: string; n: number }> = [
    { k: 'breakout', label: '放量突破', desc: '量比放大 · 创 60 日新高', n: data.breakoutStocks.length },
    { k: 'high-break', label: '突破前高', desc: '突破前期高点 · 趋势延续', n: data.highBreakStocks.length },
    { k: 'low-position', label: '低位放量', desc: '低位启动 · 资金异动', n: data.lowPositionStocks.length },
  ]

  return (
    <div>
      <PageHeader
        title="异动雷达"
        tradeDateSlash={idx.tradeDateSlash}
        _originalTradeDate={idx.tradeDate}
        liveTag="收盘复盘数据"
        subtitle="量价共振信号 · 三种形态统一扫描"
        lastUpdatedAt={useLive().fetchedAt}
      />

      {/* 信号卡 = 筛选器 */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: 12,
          marginBottom: 16,
        }}>
        {cards.map((c) => {
          const active = type === c.k
          return (
            <button
              key={c.k}
              onClick={() => setType(c.k)}
              style={{
                textAlign: 'left',
                padding: '14px 16px',
                background: '#fff',
                border: `1px solid ${active ? '#111827' : '#E5E7EB'}`,
                boxShadow: active ? 'inset 0 0 0 1px #111827' : 'none',
                borderRadius: 12,
                cursor: 'pointer',
              }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: COLOR_TEXT }}>{c.label}</div>
              <div style={{ fontSize: 22, fontWeight: 700, color: COLOR_TEXT, margin: '4px 0 2px' }}>
                {c.n}
                <span style={{ fontSize: 12, fontWeight: 400, color: '#86909C', marginLeft: 4 }}>
                  只
                </span>
              </div>
              <div style={{ fontSize: 11, color: '#86909C' }}>{c.desc}</div>
            </button>
          )
        })}
      </div>

      {/* 复用原页面(embedded 关闭它自带的标题),筛选规则/分页保持原样 */}
      <AnomalyStock key={type} type={type} data={data} embedded />
    </div>
  )
}
