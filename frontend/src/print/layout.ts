/** How a page is put together. Plain functions, tested in frontend/tests/print.test.mjs. */
import type { Band, Box, Col, Design, Letterhead, PrintData, PrintTable, Row } from './types'

// ---------------------------------------------------------------- wording: {fields}
const FIELD = /\{([a-z_]+)\}/g
/** Puts the values into a text. A line, or a part between " · " marks, whose fields are all empty is left out:
 *  "Phone {phone} · Email {email}" leaves no gap and no stray label when there is no phone. */
export function fill(text: string, fields: Record<string, string>): string {
  const wanted = (part: string) => {
    const used = [...part.matchAll(FIELD)].map(m => m[1]).filter(k => k in fields)
    return !used.length || used.some(k => fields[k])
  }
  return text.split('\n').filter(wanted).map(line => line.split(' · ').filter(wanted).join(' · ').replace(FIELD, (whole, k) => k in fields ? fields[k] : whole)).join('\n')
}
/** Field names in a text that this report or document does not have (a typing mistake, most likely). */
export const unknownFields = (text: string, fields: Record<string, string>) => [...text.matchAll(FIELD)].map(m => m[1]).filter(k => !(k in fields))

// ---------------------------------------------------------------- columns and rows
export const choiceKey = (c: Col) => c.group ?? c.key
/** The columns to print, in the template's order. Columns the template doesn't mention keep their usual place at the end. */
export function pickColumns(cols: Col[], design: Pick<Design, 'columns' | 'size'>): { shown: Col[]; left: Col[] } {
  const rank = new Map(design.columns.map((c, i) => [c.key, i])); const choice = new Map(design.columns.map(c => [c.key, c]))
  const order = cols.map((c, i) => ({ c, at: rank.get(choiceKey(c)) ?? 1000 + i, i })).sort((a, b) => a.at - b.at || a.i - b.i).map(x => x.c)
  const on = (c: Col) => choice.get(choiceKey(c))?.show ?? !c.off
  let shown = order.filter(on)
  if (!shown.length) shown = order.filter(c => !c.off).slice(0, 1)          // a table without columns would print nothing at all
  return {
    // usual widths are meant for 9 point text and follow the size; a width someone typed in is kept as it is
    shown: shown.map(c => { const x = choice.get(choiceKey(c)); return { ...c, label: x && !c.group && x.label ? x.label : c.label, w: x?.w ?? (c.w && c.w * design.size / 9) } }),
    left: order.filter(c => !shown.includes(c) && !c.off),
  }
}
/** Column widths in mm that add up to the page: fixed ones as asked, the rest shared by the open-ended columns. When there are too many
 *  columns everything shrinks together, and `fit` (below 1) says how much smaller the table's text must be. */
export function widths(cols: Col[], total: number): { w: number[]; fit: number } {
  const free = cols.filter(c => c.w == null).length; const fixed = cols.reduce((t, c) => t + (c.w ?? 0), 0); const least = Math.min(24, total / 3)
  const need = fixed + least * free
  if (need > total) return { w: cols.map(c => (c.w ?? least) * total / need), fit: total / need }
  return { w: cols.map(c => free ? c.w ?? (total - fixed) / free : c.w! * total / fixed), fit: 1 }
}
/** The words of a total line ("Net profit") move to the first text column when the column they usually stand in is not printed. */
export function labelled(row: Row, all: Col[], shown: Col[]): Row['cells'] {
  if (row.kind === 'line' && !row.tag) return row.cells
  const at = all.find(c => c.kind !== 'num' && row.cells[c.key]); const to = shown.find(c => c.kind !== 'num')
  return !at || !to || shown.some(c => c.key === at.key) ? row.cells : { ...row.cells, [to.key]: row.cells[at.key] }
}
/** Leaves out lines without any amount when asked. Totals never change: they come from the ledger, not from the lines shown. */
export function pickRows(rows: Row[], hideZero: boolean): { rows: Row[]; left: number } {
  if (!hideZero) return { rows, left: 0 }
  const kept = rows.filter(r => !(r.kind === 'line' && r.zero))
  return { rows: kept, left: rows.length - kept.length }
}
/** What a reader should know is missing. Not something a template can switch off. */
export function hiddenNote(table: PrintTable, design: Design): string {
  const { left } = pickColumns(table.columns, design); const n = pickRows(table.rows, design.hide_zero).left
  const names = [...new Set(left.filter(c => c.tell).map(c => c.group ?? c.label))]
  return [names.length ? `Not shown: ${names.join(', ')}.` : '', n ? `${n} line${n === 1 ? '' : 's'} without any amount ${n === 1 ? 'is' : 'are'} not shown.` : ''].filter(Boolean).join(' ')
}

// ---------------------------------------------------------------- boxes that grow
export interface Placed extends Box { top: number; height: number }
/** Boxes grow to fit what is in them and push down whatever sits below them, so a long address never prints over the next line.
 *  `needs` is the real height of each box's content in mm. */
export function settle(band: Band, needs: Record<string, number>): { boxes: Placed[]; height: number } {
  const done: Placed[] = []; const eps = 0.05
  for (const b of [...band.boxes].sort((a, c) => a.y - c.y || a.x - c.x)) {
    let push = 0
    for (const a of done) {
      const above = a.y + a.h <= b.y + eps && a.y < b.y; const sameColumn = a.x < b.x + b.w - eps && b.x < a.x + a.w - eps
      if (above && sameColumn) push = Math.max(push, a.top + a.height - (a.y + a.h))
    }
    const need = b.type === 'text' ? needs[b.id] ?? b.h : b.h
    done.push({ ...b, top: b.y + push, height: Math.max(b.h, need) })
  }
  const planned = Math.max(0, ...band.boxes.map(b => b.y + b.h)); const real = Math.max(0, ...done.map(b => b.top + b.height))
  return { boxes: band.boxes.map(b => done.find(d => d.id === b.id)!), height: Math.max(band.height, real + Math.max(0, band.height - planned)) }
}

// ---------------------------------------------------------------- pages
export interface Piece { table: number; from: number; to: number }          // rows from..to of a table (its headings are repeated)
/** Always in this order: top area, table, remarks, bottom area (totals, signatures), extra tables. */
export interface Page { header: boolean; pieces: Piece[]; tail: boolean; footer: boolean; later: Piece[] }
export interface Heights { header: number; footer: number; tail: number; tables: { head: number; title: number; rows: number[]; keep: boolean[]; last?: boolean }[] }
/** Splits everything over pages of `room` mm. Headings repeat on each page, a heading never ends a page, and the closing part is never cut in two. */
export function paginate(h: Heights, room: number): Page[] {
  const pages: Page[] = [{ header: true, pieces: [], tail: false, footer: false, later: [] }]; let used = h.header
  const eps = 0.01; const fresh = () => { pages.push({ header: false, pieces: [], tail: false, footer: false, later: [] }); used = 0 }
  const place = (last: boolean) => h.tables.forEach((t, ti) => {
    if (!!t.last !== last) return
    let i = 0
    while (i < t.rows.length) {
      const top = (i === 0 ? t.title : 0) + t.head
      const group = (k: number) => { let need = 0; do { need += t.rows[k] } while (t.keep[k++] && k < t.rows.length); return need }      // a heading and its first line
      if (used > eps && used + top + group(i) > room + eps) fresh()
      let at = used + top; const from = i
      do { at += t.rows[i]; i++ } while (i < t.rows.length && at + group(i) <= room + eps)
      pages[pages.length - 1][last ? 'later' : 'pieces'].push({ table: ti, from, to: i }); used = at
      if (i < t.rows.length) fresh()
    }
  })
  place(false)
  if (h.tail) { if (used > eps && used + h.tail > room + eps) fresh(); pages[pages.length - 1].tail = true; used += h.tail }
  if (h.footer) { if (used > eps && used + h.footer > room + eps) fresh(); pages[pages.length - 1].footer = true; used += h.footer }
  place(true)
  return pages
}

// ---------------------------------------------------------------- automatic arrangement
const box = (id: string, type: Box['type'], x: number, y: number, w: number, h: number, more: Partial<Box> = {}): Box =>
  ({ id, type, x, y, w, h, text: '', size: 9, bold: false, italic: false, align: 'left', color: '#000000', thick: 0.3, ...more })
/** Which company lines the letterhead shows, as field names. */
export function companyLines(lh: Letterhead): string {
  return [lh.tagline, lh.show_address && '{company_address}', [lh.show_reg_no && 'Reg. no. {company_reg_no}', lh.show_tax_no && 'Tax no. {company_tax_no}'].filter(Boolean).join(' · '),
    [lh.show_phone && 'Tel. {company_phone}', lh.show_email && '{company_email}', lh.show_website && '{company_website}'].filter(Boolean).join(' · ')].filter(Boolean).join('\n')
}
/** The boxes above and below the table when nobody has arranged them by hand. The designer starts from exactly these. */
export function arrange(kind: string, design: Design, lh: Letterhead, data: PrintData, width: number): { header: Band; footer: Band } {
  const head: Box[] = []; const foot: Box[] = []; const s = design.size; const line = s * 0.3528 * 1.35; let y = 0
  const report = kind.includes('-') || kind === 'ageing'
  if (kind === 'RECEIPT') {
    if (design.letterhead) {
      if (lh.logo && lh.receipt_logo) { head.push(box('logo', 'logo', width * 0.2, 0, width * 0.6, 14)); y = 16 }
      head.push(box('company', 'text', 0, y, width, line * 1.2, { text: '{company_name}', size: s + 2, bold: true, align: 'center' })); y += line * 1.2
      head.push(box('details', 'text', 0, y, width, line, { text: companyLines(lh), size: s - 1, align: 'center' })); y += line + 1
    } else { head.push(box('company', 'text', 0, y, width, line * 1.2, { text: '{company_name}', size: s + 2, bold: true, align: 'center' })); y += line * 1.2 }
    head.push(box('title', 'text', 0, y, width, line, { text: '{title} {doc_no}\n{date_time}\nCashier: {cashier}\nCustomer: {party_name}', size: s, align: 'center' })); y += line + 1
    head.push(box('rule', 'line', 0, y, width, 0.5)); y += 1.5
    foot.push(box('rule2', 'line', 0, 1, width, 0.5), box('total', 'text', 0, 2.5, width, line * 1.3, { text: 'TOTAL||{total}', size: s + 2, bold: true }))
    foot.push(box('paid', 'text', 0, 2.5 + line * 1.3 + 0.5, width, line, { text: '{payments}', size: s })); let f = 4 + line * 2.3
    if (design.notes) { foot.push(box('notes', 'text', 0, f, width, line, { text: design.notes, size: s, align: 'center' })); f += line + 1 }
    foot.push(box('thanks', 'text', 0, f, width, line, { text: lh.receipt_message, size: s, align: 'center' })); f += line
    return { header: { height: y, boxes: head }, footer: { height: f + 2, boxes: foot } }
  }
  if (design.letterhead) {
    const side = !!lh.logo && lh.align !== 'center'; const logoW = 45; const lx = side && lh.align === 'left' ? logoW + 4 : 0; const lw = width - (side ? logoW + 4 : 0); let top = 0
    if (lh.logo) { head.push(box('logo', 'logo', lh.align === 'left' ? 0 : lh.align === 'right' ? width - logoW : 0, 0, side ? logoW : width, lh.logo_height, { align: lh.align })); if (!side) top = lh.logo_height + 1 }
    const align = lh.align === 'right' && side ? 'left' : lh.align
    head.push(box('company', 'text', lx, top, lw, 6.5, { text: '{company_name}', size: 14, bold: true, color: design.color, align }))
    head.push(box('details', 'text', lx, top + 7, lw, 4, { text: companyLines(lh), size: 8, color: '#444444', align }))
    y = Math.max(top + 12, side ? lh.logo_height + 1.5 : 0)
    head.push(box('rule', 'line', 0, y, width, 0.5, { color: design.color, thick: 0.5 })); y += 4
  } else { head.push(box('company', 'text', 0, 0, width, 5, { text: '{company_name}', size: 11, bold: true })); y = 7 }
  if (report) {
    const partyish = kind.endsWith('-statement'); const w = partyish ? width * 0.62 : width
    head.push(box('title', 'text', 0, y, w, 7, { text: '{title}', size: 15, bold: true, color: design.color })); y += 7.5
    head.push(box('period', 'text', 0, y, w, line, { text: partyish ? '{party_code}  {party_name}\n{party_address}\n{period}' : '{period}\n{filter}', size: s + 0.5, color: '#444444' }))
    if (partyish) head.push(box('due', 'text', width * 0.64, y - 7.5, width * 0.36, 12, { text: '{balance_label}\n{closing}', size: 13, bold: true, align: 'right' }))
    y += line + 3
  } else {
    head.push(box('title', 'text', 0, y, width * 0.55, 8, { text: '{title}', size: 17, bold: true, color: design.color }))
    head.push(box('meta', 'text', width * 0.58, y, width * 0.42, line * 3, { size: s + 0.5, text: ['No.||{doc_no}', 'Date||{doc_date}', 'Due||{due_date}', 'Reference||{reference}', 'From||{source_no}',
      '{account_label}||{method}', 'To account||{account_to}', '{location_label}||{location_from}', 'Moved to||{location_to}'].join('\n') }))
    y += 9
    if (data.fields.party_name) {
      head.push(box('party', 'text', 0, y, width * 0.55, line, { text: '{party_label}', size: s - 1, color: '#666666' }), box('party_name', 'text', 0, y + line, width * 0.55, line * 1.2, { text: '{party_name}', size: s + 2, bold: true }))
      head.push(box('party_details', 'text', 0, y + line * 2.3, width * 0.55, line, { text: '{party_address}\n{party_phone}', size: s + 0.5 })); y += line * 3.3 + 2
    } else y += line
    if (data.fields.description) { head.push(box('about', 'text', 0, y, width, line, { text: '{description}', size: s })); y += line + 2 }
  }
  let f = 2; const main = data.tables[0]?.columns ?? []
  // a delivery order printed without prices must not give the total away underneath
  const priced = !main.some(c => c.key === 'amount') || pickColumns(main, design).shown.some(c => c.key === 'amount')
  if (data.sums && priced) { foot.push(box('sums', 'text', width * 0.55, f, width * 0.45, line * 1.4, { text: data.sums, size: s + 1.5, bold: true })); f += line * 1.4 + 2 }
  if (design.notes) { foot.push(box('notes', 'text', 0, f, width, line, { text: design.notes, size: s })); f += line + 2 }
  const names = design.signatures.filter(x => x.trim())
  if (names.length) {
    const gap = 8; const w = (width - gap * (names.length - 1)) / Math.max(names.length, 2); f += 14
    names.forEach((n, i) => foot.push(box(`sign${i}`, 'line', i * (w + gap), f, w, 0.5), box(`name${i}`, 'text', i * (w + gap), f + 1, w, line * 2, { text: `${n}\nDate:`, size: s }))); f += 1 + line * 2
  }
  return { header: { height: y, boxes: head }, footer: { height: foot.length ? f + 1 : 0, boxes: foot } }
}
