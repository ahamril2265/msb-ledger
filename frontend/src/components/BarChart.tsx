import { useState } from 'react'
import { Group, Text } from '@mantine/core'
import { useApp } from '../app-context'

/** Monthly bars, stacked by company. One series per company; each company keeps its colour (its place in the company
 *  list, i.e. the order they were set up), never its rank in the data. Eight validated slots, then they repeat. */

export default function BarChart({ rows, money }: { rows: { month: string; company: string; sales: number; cogs: number }[]; money: (v: any) => string }) {
  const [tip, setTip] = useState<{ x: number; y: number; m: string } | null>(null)
  const { me } = useApp()
  const order = me?.companies.map(c => c.code) ?? []
  const NAMES: Record<string, string> = Object.fromEntries((me?.companies ?? []).map(c => [c.code, c.name]))
  const COMPANY_COLOR: Record<string, string> = Object.fromEntries(order.map((c, i) => [c, `var(--series-${(i % 8) + 1})`]))
  const months = [...new Set(rows.map(r => r.month))].sort()
  const companies = [...order.filter(c => rows.some(r => r.company === c)), ...[...new Set(rows.map(r => r.company))].filter(c => !order.includes(c))]
  for (const c of companies) if (!COMPANY_COLOR[c]) COMPANY_COLOR[c] = `var(--series-${(Object.keys(COMPANY_COLOR).length % 8) + 1})`
  const totals = months.map(m => rows.filter(r => r.month === m).reduce((s, r) => s + Number(r.sales), 0))
  const max = Math.max(1, ...totals)
  const step = niceStep(max); const top = Math.ceil(max / step) * step
  const W = 640, H = 240, L = 64, B = 28, T = 10
  const bw = Math.min(56, ((W - L) / Math.max(months.length, 1)) * 0.55)
  const x = (i: number) => L + ((W - L) / months.length) * (i + 0.5)
  const y = (v: number) => T + (H - T - B) * (1 - v / top)
  const label = (m: string) => new Date(m + '-01').toLocaleDateString('en-GB', { month: 'short', year: '2-digit' })
  if (!months.length) return <Text c="dimmed" size="sm" py="xl" ta="center">No sales recorded in MSB Ledger yet.</Text>
  return (
    <div style={{ position: 'relative' }}>
      {companies.length > 1 && <Group gap="md" mb={6}>{companies.map(c => <Group key={c} gap={6}><span style={{ width: 10, height: 10, borderRadius: 3, background: COMPANY_COLOR[c], display: 'inline-block' }} /><Text size="xs">{NAMES[c]}</Text></Group>)}</Group>}
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Monthly sales">
        {Array.from({ length: Math.round(top / step) + 1 }, (_, k) => k * step).map(v => (
          <g key={v}><line x1={L} x2={W} y1={y(v)} y2={y(v)} stroke="var(--grid)" strokeWidth={1} />
            <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize={11} fill="var(--text-secondary)">{compact(v)}</text></g>))}
        {months.map((m, i) => {
          let base = 0
          return (
            <g key={m}>
              {companies.map((c, ci) => {
                const r = rows.find(r => r.month === m && r.company === c); const v = Number(r?.sales || 0)
                if (!v) return null
                const y0 = y(base), y1 = y(base + v); base += v
                const isTop = ci === companies.length - 1 || !companies.slice(ci + 1).some(cc => rows.find(r => r.month === m && r.company === cc && Number(r.sales)))
                const h = Math.max(1, y0 - y1 - (ci > 0 ? 2 : 0))
                return <path key={c} d={roundedTop(x(i) - bw / 2, y1, bw, h, isTop ? 4 : 0)} fill={COMPANY_COLOR[c]} />
              })}
              <text x={x(i)} y={H - 8} textAnchor="middle" fontSize={11} fill="var(--text-secondary)">{label(m)}</text>
              <rect x={x(i) - (W - L) / months.length / 2} y={T} width={(W - L) / months.length} height={H - T - B} fill="transparent"
                onMouseMove={e => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setTip({ x: (x(i) / W) * b.width, y: (y(totals[i]) / H) * b.height, m }) }}
                onMouseLeave={() => setTip(null)} />
            </g>)
        })}
        <line x1={L} x2={W} y1={y(0)} y2={y(0)} stroke="var(--axis)" strokeWidth={1} />
      </svg>
      {tip && <div className="chart-tip" style={{ left: tip.x, top: tip.y }}>
        <div style={{ fontWeight: 600, marginBottom: 2 }}>{label(tip.m)}</div>
        {companies.map(c => { const r = rows.find(r => r.month === tip.m && r.company === c); return r ? <div key={c}>{NAMES[c]}: {money(r.sales)} · profit {money(Number(r.sales) - Number(r.cogs))}</div> : null })}
      </div>}
    </div>
  )
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  r = Math.min(r, h, w / 2)
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`
}
function niceStep(max: number) { const raw = max / 4; const p = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw)! }
function compact(v: number) { return v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(v >= 1e4 ? 0 : 1) + 'k' : String(v) }
