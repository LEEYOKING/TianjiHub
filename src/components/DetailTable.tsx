/**
 * 公共表格样式 — 全站统一
 * 用户反馈:全部主要列居中对齐,字号 14px,字重 700,黑色 #111827
 * 列名不换行
 */
export const HEAD_STYLE: React.CSSProperties = {
  padding: '10px 8px',
  textAlign: 'center',
  color: '#111827',
  background: '#F7F8FA',
  fontSize: 14,
  fontWeight: 700,
  borderBottom: '1px solid #E5E6EB',
  whiteSpace: 'nowrap',
}

export const CELL_STYLE: React.CSSProperties = {
  padding: '10px 8px',
  textAlign: 'center',
  color: '#111827',
  fontSize: 14,
  fontWeight: 700,
  borderTop: '1px solid #F0F0F0',
  whiteSpace: 'nowrap',
}
