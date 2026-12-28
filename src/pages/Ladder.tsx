// 涨跌停梯队 — 合并「连板天梯」「跌停梯队」「封成比评分」三个板块
// 结构分两层,刻意拉开视觉层级:
//   ① 今日情绪:只读的上下文信息,浅色 pill 标签 + 指标组,不做任何点击
//   ② 分段控件:整条灰槽内嵌三段,选中段为浮起的白卡 —— 一眼就是「页面三大板块」而非筛选器
import { useState } from 'react'
import { PageHeader } from './Overview'
import type { ReportData } from '../data/loader'
import { useLive } from '../App'
import LimitUp from './LimitUp'
import LimitDown from './LimitDown'
import Surgery from './Surgery'
import { COLOR_DOWN, COLOR_PURPLE, COLOR_TEXT, COLOR_UP } from '../utils/format'

type LadderTab = 'up' | 'down' | 'seal'

const SEG: Array<{ k: LadderTab; label: string }> = [
  { k: 'up', label: '连板天梯' },
  { k: 'down', label: '跌停梯队' },
  { k: 'seal', label: '封成比评分' },
]

// 每个板块的识别色,用色点代替图标:红=涨停侧、绿=跌停侧、紫=封单强度
const SEG_DOT: Record<LadderTab, string> = {
  up: COLOR_UP,
  down: COLOR_DOWN,
  seal: COLOR_PURPLE,
}

export default function Ladder({
  data,
  initialTab = 'up',
}: {
  data: ReportData
  initialTab?: LadderTab
}) {
  const [tab, setTab] = useState<LadderTab>(initialTab)
  const [hover, setHover] = useState<LadderTab | null>(null)
  const idx = data.marketOverview
  const upN = data.limitUpStocks.length
  const downN = data.limitDownStocks.length
  // 封成比卡片:盘中实时层会覆盖静态快照,这里只用于分段徽章
  const sealN = data.surgery?.sealCards?.length || 0
  const maxBoard = data.limitUpStocks.reduce((m, s) => Math.max(m, s.consecutiveDays || 0), 0)
  const broken = idx.brokenLimitCount || 0
  const brokenRate = upN + broken > 0 ? Math.round((broken * 100) / (upN + broken)) : 0

  const metrics = [
    { label: '涨停', value: `${idx.limitUpCount ?? upN}`, color: COLOR_UP },
    { label: '跌停', value: `${idx.limitDownCount ?? downN}`, color: COLOR_DOWN },
    { label: '最高连板', value: maxBoard ? `${maxBoard} 板` : '-' },
    { label: '炸板', value: `${broken}`, color: broken ? COLOR_DOWN : undefined },
    { label: '炸板率', value: `${brokenRate}%` },
  ]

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

      {/* ① 今日情绪:只读信息,标签与数值分层,不参与导航 */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 22,
          flexWrap: 'wrap',
          background: '#fff',
          border: '1px solid #EDEFF2',
          borderRadius: 12,
          padding: '12px 18px',
          marginBottom: 14,
          boxShadow: '0 1px 3px rgba(17, 24, 39, 0.04), 0 0 30px 5px rgba(17, 24, 39, 0.02)',
        }}>
        <span
          style={{
            flex: 'none',
            fontSize: 12,
            fontWeight: 600,
            color: '#4E5969',
            background: '#F5F7FA',
            border: '1px solid #EDEFF2',
            borderRadius: 6,
            padding: '4px 10px',
            letterSpacing: 0.3,
          }}>
          今日情绪
        </span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 30, flex: 1, flexWrap: 'wrap' }}>
          {metrics.map((m) => (
            <div key={m.label} style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <span style={{ fontSize: 11, color: '#A9AEB8', letterSpacing: 0.3 }}>{m.label}</span>
              <span
                style={{
                  fontSize: 19,
                  fontWeight: 700,
                  lineHeight: 1.1,
                  color: m.color || COLOR_TEXT,
                  fontVariantNumeric: 'tabular-nums',
                }}>
                {m.value}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* ② 三个板块的分段控件:灰槽内嵌,选中段白卡浮起 */}
      <div
        role="tablist"
        style={{
          display: 'flex',
          gap: 4,
          padding: 4,
          /* 槽底比页面底色更深一档,白卡才能"浮"起来;去掉边框避免双线 */
          background: '#E9EBEF',
          borderRadius: 12,
          marginBottom: 12,
        }}>
        {SEG.map((s) => {
          const active = tab === s.k
          const n = s.k === 'up' ? upN : s.k === 'down' ? downN : sealN
          return (
            <button
              key={s.k}
              role="tab"
              aria-selected={active}
              onClick={() => setTab(s.k)}
              onMouseEnter={() => setHover(s.k)}
              onMouseLeave={() => setHover(null)}
              style={{
                flex: 1,
                minWidth: 0,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 7,
                padding: '9px 10px',
                border: 'none',
                borderRadius: 9,
                cursor: 'pointer',
                whiteSpace: 'nowrap',
                background: active ? '#fff' : hover === s.k ? 'rgba(255, 255, 255, 0.65)' : 'transparent',
                boxShadow: active
                  ? '0 1px 2px rgba(17, 24, 39, 0.05), 0 4px 12px -6px rgba(17, 24, 39, 0.18)'
                  : 'none',
                color: active ? COLOR_TEXT : '#6B7280',
                fontSize: 13.5,
                fontWeight: active ? 600 : 500,
                transition: 'background 0.16s ease, color 0.16s ease, box-shadow 0.16s ease',
              }}>
              <span
                className="tj-seg-dot"
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  flex: 'none',
                  background: active ? SEG_DOT[s.k] : '#C9CDD4',
                  transition: 'background 0.16s ease',
                }}
              />
              {s.label}
              <span
                style={{
                  fontSize: 11,
                  fontWeight: 600,
                  fontVariantNumeric: 'tabular-nums',
                  padding: '1px 7px',
                  borderRadius: 9,
                  /* 未选中徽章要比槽底(#E9EBEF)深一档,否则会溶进槽里看不见 */
                  background: active ? '#F2F3F5' : '#DFE2E7',
                  color: active ? '#4E5969' : '#5C6470',
                }}>
                {n}
              </span>
            </button>
          )
        })}
      </div>

      {/* 各板块独立挂载:标签筛选/分页状态互不影响 */}
      {tab === 'up' && <LimitUp data={data} embedded />}
      {tab === 'down' && <LimitDown data={data} embedded />}
      {tab === 'seal' && <Surgery data={data} embedded />}
    </div>
  )
}
