import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { arrange, fill, hiddenNote, labelled, paginate, pickColumns, pickRows, settle, widths, type Page, type Piece } from './layout'
import { commonFields, num } from './data'
import { PAPER, PX, type Band, type Box, type Col, type Design, type PrintData, type PrintSetup, type PrintTable, type Row } from './types'

export interface Job { kind: string; design: Design; data: PrintData; setup: Pick<PrintSetup, 'company' | 'letterhead'>; user: string }
export const FONTS: Record<Design['font'], string> = { sans: 'Arial, Helvetica, sans-serif', serif: 'Georgia, "Times New Roman", serif', mono: '"Courier New", Courier, monospace' }
const LINE = 1.35; const mm = (v: number) => `${v}mm`

/** Everything about a job that can be worked out before measuring. Also used by the designer, so both show the same thing. */
export function prepare(job: Job) {
  const { design, data, setup, kind } = job; const roll = design.paper === '80mm' || design.paper === '58mm'
  const [pw, ph] = PAPER[design.paper]; const [w, h] = design.orientation === 'landscape' && !roll ? [ph, pw] : [pw, ph]
  const room = Math.max(20, w - 2 * design.margin)
  const own = commonFields(setup.company, { symbol: '', all: false, user: job.user, places: 1 })
  const fields: Record<string, string> = { ...own, ...data.fields }; fields.title = fill(design.title.trim() || data.title, fields)
  const auto = arrange(kind, design, setup.letterhead, data, room)
  return { roll, w, h, room, fields, header: design.header ?? auto.header, footer: design.footer ?? auto.footer }
}

/** What is inside a box. "Total||12.00" puts the first part left and the second part right. */
export function BoxContent({ b, fields, logo }: { b: Box; fields: Record<string, string>; logo: string | null }) {
  if (b.type === 'line') return <div style={{ borderTop: `${b.thick}mm solid ${b.color}`, width: '100%' }} />
  if (b.type === 'rect') return <div style={{ border: `${b.thick}mm solid ${b.color}`, width: '100%', height: '100%', boxSizing: 'border-box' }} />
  if (b.type === 'logo') return logo ? <img src={logo} alt="" style={{ width: '100%', height: '100%', objectFit: 'contain', objectPosition: b.align === 'center' ? 'center' : `${b.align} top`, display: 'block' }} /> : null
  const t = fill(b.text, fields)
  if (!t) return null
  return <div style={{ fontSize: `${b.size}pt`, lineHeight: LINE, fontWeight: b.bold ? 700 : 400, fontStyle: b.italic ? 'italic' : 'normal', textAlign: b.align, color: b.color, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
    {t.split('\n').map((l, i) => { const [a, ...r] = l.split('||'); return r.length ? <div key={i} style={{ display: 'flex', justifyContent: 'space-between', gap: '3mm', textAlign: 'left' }}><span>{a}</span><span style={{ textAlign: 'right' }}>{r.join(' ')}</span></div> : <div key={i}>{l || '\u00a0'}</div> })}
  </div>
}

function BandView({ band, needs, fields, logo }: { band: Band; needs: Record<string, number>; fields: Record<string, string>; logo: string | null }) {
  const s = settle(band, needs)
  return <div style={{ position: 'relative', height: mm(s.height) }}>
    {s.boxes.map(b => <div key={b.id} style={{ position: 'absolute', left: mm(b.x), top: mm(b.top), width: mm(b.w), height: mm(b.height) }}><BoxContent b={b} fields={fields} logo={logo} /></div>)}
  </div>
}

interface Ready { cols: Col[]; all: Col[]; rows: Row[]; w: number[]; fit: number; title?: string; empty?: string }
export function readyTable(t: PrintTable, design: Design, room: number, main: boolean): Ready {
  const cols = main ? pickColumns(t.columns, design).shown : t.columns.filter(c => !c.off).map(c => ({ ...c, w: c.w && c.w * design.size / 9 }))
  return { cols, all: t.columns, rows: pickRows(t.rows, main && design.hide_zero).rows, ...widths(cols, room), title: t.title, empty: t.empty }
}

export function TableView({ t, design, from = 0, to = t.rows.length, bare }: { t: Ready; design: Design; from?: number; to?: number; bare?: boolean }) {
  const s = design.table; const line = '#c9ced6'; const pad = `${bare ? 0.4 : 0.8}mm ${bare ? 0.5 : 1.2}mm`
  const cell = (c: Col, more: CSSProperties = {}): CSSProperties => ({ padding: pad, verticalAlign: 'top', textAlign: c.kind === 'num' ? 'right' : 'left', whiteSpace: c.kind === 'text' ? 'pre-line' : 'nowrap', overflowWrap: 'anywhere', fontVariantNumeric: 'tabular-nums',
    border: s === 'grid' ? `0.2mm solid ${line}` : undefined, borderBottom: s === 'lines' ? `0.15mm solid ${line}` : s === 'grid' ? `0.2mm solid ${line}` : undefined, ...more })
  return <table style={{ width: '100%', tableLayout: 'fixed', borderCollapse: 'separate', borderSpacing: 0, fontSize: `${design.size * Math.max(t.fit, 0.55)}pt`, lineHeight: LINE }}>
    <colgroup>{t.w.map((w, i) => <col key={i} style={{ width: mm(w) }} />)}</colgroup>
    {!bare && <thead><tr>{t.cols.map(c => <th key={c.key} style={cell(c, { whiteSpace: 'normal', verticalAlign: 'bottom', fontWeight: 700, color: s === 'striped' ? '#ffffff' : design.color, background: s === 'striped' ? design.color : undefined, borderBottom: s === 'grid' ? `0.2mm solid ${line}` : `0.4mm solid ${design.color}` })}>{c.label}</th>)}</tr></thead>}
    <tbody>
      {t.rows.slice(from, to).map((r, k) => {
        const i = from + k; const strong = r.kind !== 'line'
        if (r.kind === 'heading') return <tr key={i}><td colSpan={t.cols.length} style={{ padding: '2.4mm 1.2mm 0.8mm', fontWeight: 700, color: design.color }}>{Object.values(r.cells).find(Boolean)}</td></tr>
        const cells = labelled(r, t.all, t.cols)
        return <tr key={i} style={{ background: s === 'striped' && !strong && i % 2 ? '#f3f5f8' : undefined }}>{t.cols.map(c => <td key={c.key} style={cell(c, strong ? { fontWeight: 700, borderTop: `0.25mm solid ${r.kind === 'grand' ? design.color : '#777777'}`, borderBottom: r.kind === 'grand' ? `0.5mm solid ${design.color}` : 'none' } : {})}>{cells[c.key] ?? ''}</td>)}</tr>
      })}
      {!t.rows.length && <tr><td colSpan={t.cols.length} style={{ padding: '4mm 1.2mm', textAlign: 'center', color: '#666666' }}>{t.empty ?? 'Nothing to show.'}</td></tr>}
    </tbody>
  </table>
}
const Heading = ({ t, design }: { t: Ready; design: Design }) => t.title ? <div style={{ fontSize: `${design.size + 1}pt`, fontWeight: 700, padding: '4mm 1.2mm 1mm', color: design.color }}>{t.title}</div> : null

/** Lays a job out on pages. `measurer` must be rendered somewhere; `pages` is null until everything has been measured. */
export function usePages(job: Job | null) {
  const holder = useRef<HTMLDivElement>(null); const [plan, setPlan] = useState<{ job: Job; pages: Page[]; needs: Record<string, number>; height: number } | null>(null)
  const [now] = useState(() => new Date())
  const p = useMemo(() => {
    if (!job) return null
    const base = prepare(job); const { design, data } = job
    const tables = data.tables.map((t, i) => ({ ...readyTable(t, design, base.room, i === 0), last: !!t.optional })).filter(t => !t.last || design.extra)
    const notes = [...data.remarks, data.tables[0] ? hiddenNote(data.tables[0], design) : ''].filter(Boolean)
    const small = [fill(job.setup.letterhead.footer, base.fields), design.printed_at ? `Printed ${now.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}${job.user ? ` by ${job.user}` : ''}` : ''].filter(Boolean)
    return { ...base, tables, notes, small }
  }, [job, now])
  useLayoutEffect(() => {
    const el = holder.current
    if (!job || !p || !el) return
    const size = (e: Element | null) => e ? e.getBoundingClientRect().height / PX : 0
    const needs: Record<string, number> = {}
    el.querySelectorAll<HTMLElement>('[data-box]').forEach(e => { needs[e.dataset.box!] = size(e) })
    const part = (band: Band, k: string) => band.boxes.length || band.height ? settle(band, Object.fromEntries(band.boxes.map(b => [b.id, needs[k + b.id] ?? b.h]))).height : 0
    const bottom = p.roll ? 0 : size(el.querySelector('[data-bottom]'))
    const heights = { header: part(p.header, 'h.'), footer: part(p.footer, 'f.'), tail: size(el.querySelector('[data-tail]')),
      tables: p.tables.map((t, i) => { const e = el.querySelector(`[data-table="${i}"]`)!; const rows = [...e.querySelectorAll('tbody > tr')].map(size)
        return { last: t.last, head: size(e.querySelector('thead')), title: size(e.querySelector('[data-title]')), rows, keep: rows.map((_, k) => t.rows[k]?.kind === 'heading' || (k + 1 < t.rows.length && ['total', 'grand'].includes(t.rows[k + 1].kind))) } }) }
    const all = heights.header + heights.footer + heights.tail + heights.tables.reduce((t, x) => t + x.head + x.title + x.rows.reduce((a, b) => a + b, 0), 0)
    setPlan({ job, needs, pages: paginate(heights, p.roll ? Infinity : p.h - 2 * job.design.margin - bottom), height: p.roll ? Math.max(40, Math.ceil(all + 2 * job.design.margin + 2)) : p.h })
  }, [job, p])

  const measurer = job && p ? createPortal(<div ref={holder} aria-hidden className="print-measure" style={{ width: mm(p.room), fontFamily: FONTS[job.design.font] }}>
    {([['h.', p.header], ['f.', p.footer]] as const).map(([k, band]) => band.boxes.filter(b => b.type === 'text').map(b => <div key={k + b.id} data-box={k + b.id} style={{ width: mm(b.w) }}><BoxContent b={b} fields={p.fields} logo={null} /></div>))}
    {p.tables.map((t, i) => <div key={i} data-table={i}><div data-title=""><Heading t={t} design={job.design} /></div><TableView t={t} design={job.design} bare={p.roll} /></div>)}
    <div data-tail=""><Tail notes={p.notes} design={job.design} /></div>
    <div data-bottom=""><Bottom small={p.small} page={job.design.page_numbers ? `${loose(p.fields)}Page 10 of 10` : ''} /></div>
  </div>, document.body) : null

  // a plan made for an earlier version of the job is still shown until the new one is measured (the same tick), never mixed with it
  const pages: ReactNode[] | null = job && p && plan && plan.job === job ? plan.pages.map((g, i) => {
    const needs = (k: string, band: Band) => Object.fromEntries(band.boxes.map(b => [b.id, plan.needs[k + b.id] ?? b.h])); const logo = job.setup.letterhead.logo
    const piece = (x: Piece) => <div key={`${x.table}:${x.from}`}>{x.from === 0 && <Heading t={p.tables[x.table]} design={job.design} />}<TableView t={p.tables[x.table]} design={job.design} from={x.from} to={x.to} bare={p.roll} /></div>
    return <div key={i} className="print-page" style={{ width: mm(p.w), height: mm(plan.height), padding: mm(job.design.margin), fontFamily: FONTS[job.design.font] }}>
      {g.header && <BandView band={p.header} needs={needs('h.', p.header)} fields={p.fields} logo={logo} />}
      {g.pieces.map(piece)}
      {g.tail && <Tail notes={p.notes} design={job.design} />}
      {g.footer && <BandView band={p.footer} needs={needs('f.', p.footer)} fields={p.fields} logo={logo} />}
      {g.later.map(piece)}
      {!p.roll && <div style={{ position: 'absolute', left: mm(job.design.margin), right: mm(job.design.margin), bottom: mm(job.design.margin) }}><Bottom small={p.small} page={job.design.page_numbers ? `${i ? loose(p.fields) : ''}Page ${i + 1} of ${plan.pages.length}` : ''} /></div>}
      {job.data.stamp && <div className="print-stamp" style={{ fontSize: mm(p.roll ? 14 : 34) }}>{job.data.stamp}</div>}
    </div>
  }) : null
  // where the automatic arrangement really put things: what the designer starts from
  const baked = pages && p && plan ? (['header', 'footer'] as const).map((k): Band => {
    const s = settle(p[k], Object.fromEntries(p[k].boxes.map(b => [b.id, plan.needs[k[0] + '.' + b.id] ?? b.h]))); const r = (v: number) => Math.round(v * 10) / 10
    return { height: Math.min(260, Math.ceil(s.height)), boxes: s.boxes.map(({ top, height, ...b }) => ({ ...b, x: r(b.x), w: r(b.w), y: r(top), h: r(height) })) }
  }) : null
  return { measurer, pages, baked, w: p?.w ?? 210, h: pages && plan ? plan.height : p?.h || 297 }
}
const Tail = ({ notes, design }: { notes: string[]; design: Design }) => notes.length ? <div style={{ fontSize: `${Math.max(7, design.size - 1)}pt`, lineHeight: LINE, color: '#555555', padding: '3mm 1.2mm 0' }}>{notes.map((t, i) => <div key={i} style={t.startsWith('Warning') ? { color: '#b42318', fontWeight: 700 } : undefined}>{t}</div>)}</div> : null
/** On the second page and later: what this page belongs to, in case the pages get separated. */
const loose = (f: Record<string, string>) => [f.title, f.doc_no || f.party_name].filter(Boolean).join(' ') + ' \u00b7 '
const Bottom = ({ small, page }: { small: string[]; page: string }) => small.length || page ? <div style={{ display: 'flex', justifyContent: 'space-between', gap: '6mm', fontSize: '7.5pt', lineHeight: LINE, color: '#666666', paddingTop: '2.5mm' }}>
  <div style={{ whiteSpace: 'pre-line' }}>{small.map((t, i) => <div key={i}>{t}</div>)}</div><div style={{ whiteSpace: 'nowrap', alignSelf: 'flex-end', maxWidth: '62%', overflow: 'hidden', textOverflow: 'ellipsis', flexShrink: 0 }}>{page}</div></div> : null

/** What the printer gets: kept off screen, and the only thing on the paper while it is there. */
export function PrintRoot({ pages, w, h }: { pages: ReactNode[] | null; w: number; h: number }) {
  return createPortal(<div className="print-root" aria-hidden><style>{`@page { size: ${w}mm ${h}mm; margin: 0 }`}</style>{pages}</div>, document.body)
}

/** The same pages on screen, scaled to the space there is. */
export function PagesPreview({ pages, w, h, max = 1.3 }: { pages: ReactNode[] | null; w: number; h: number; max?: number }) {
  const ref = useRef<HTMLDivElement>(null); const [room, setRoom] = useState(0)
  useEffect(() => { const o = new ResizeObserver(e => setRoom(e[0].contentRect.width)); o.observe(ref.current!); return () => o.disconnect() }, [])
  const k = Math.min(max, room / (w * PX))
  return <div ref={ref} style={{ width: '100%' }}>{k > 0 && pages?.map((p, i) => <div key={i} className="print-paper" style={{ width: w * PX * k, height: h * PX * k }}><div style={{ transform: `scale(${k})`, transformOrigin: 'top left', width: mm(w) }}>{p}</div></div>)}</div>
}
export { num }
