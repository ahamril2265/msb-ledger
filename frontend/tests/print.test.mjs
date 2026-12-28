// How printed pages are put together. Run: npm test   (Node reads the TypeScript files directly)
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { arrange, fill, hiddenNote, labelled, paginate, pickColumns, pickRows, settle, unknownFields, widths } from '../src/print/layout.ts'
import { documentData, receiptData, reportData, sampleData, commonFields, FIELD_NAMES } from '../src/print/data.ts'
import { KINDS, isReport, kindLabel, standard } from '../src/print/types.ts'

const ctx = { symbol: 'B$', all: false, user: 'Tester', places: 1, from: '2026-01-01', to: '2026-12-31' }
const lh = { logo: null, logo_height: 16, align: 'left', tagline: '', show_address: true, show_reg_no: true, show_tax_no: false, show_phone: true, show_email: true, show_website: false, footer: '', receipt_logo: true, receipt_message: 'Thank you' }
const D = (kind, more = {}) => ({ ...standard(kind), ...more })
const cents = s => Math.round(Number(String(s).replace(/[^0-9.−-]/g, '').replace('−', '-')) * 100)

test('fields are filled in; lines and parts without a value disappear', () => {
  const f = { name: 'Ali', phone: '', email: 'a@b.c', reg: '' }
  assert.equal(fill('Dear {name}\nPhone {phone}\nBye', f), 'Dear Ali\nBye')
  assert.equal(fill('Tel. {phone} · {email}', f), 'a@b.c')
  assert.equal(fill('Reg. {reg} · Tel. {phone}', f), '')
  assert.equal(fill('No.||{name}', f), 'No.||Ali')
  assert.equal(fill('{nmae} owes', f), '{nmae} owes')
  assert.deepEqual(unknownFields('{nmae} {name}', f), ['nmae'])
  assert.equal(fill('{name}', { name: '{phone} $& $1' }), '{phone} $& $1')          // a value is never read as another field or a pattern
})

test('columns: order, names, widths and hiding', () => {
  const cols = [{ key: 'code', label: 'Code', kind: 'text', w: 20 }, { key: 'name', label: 'Name', kind: 'text' }, { key: 'cost', label: 'Cost', kind: 'num', w: 25, tell: true }, { key: 'note', label: 'Note', kind: 'text', off: true }]
  const pick = (columns, size = 9) => pickColumns(cols, { columns, size })
  assert.deepEqual(pick([]).shown.map(c => c.key), ['code', 'name', 'cost'])
  assert.deepEqual(pick([{ key: 'cost', label: 'Price paid', show: true, w: 40 }, { key: 'note', label: null, show: true, w: null }, { key: 'code', label: null, show: false, w: null }]).shown.map(c => [c.key, c.label, c.w]), [['cost', 'Price paid', 40], ['note', 'Note', undefined], ['name', 'Name', undefined]])
  assert.equal(pick([], 18).shown[0].w, 40)                                           // bigger text gets wider columns
  assert.equal(pick(cols.map(c => ({ key: c.key, label: null, show: false, w: null }))).shown.length, 1)          // never an empty table
  assert.deepEqual(pick([{ key: 'gone', label: null, show: true, w: null }]).shown.length, 3)                     // a column this print doesn't have is ignored
  assert.equal(hiddenNote({ columns: cols, rows: [] }, D('IV', { columns: [{ key: 'cost', label: null, show: false, w: null }] })), 'Not shown: Cost.')
})

test('column widths always fill the page exactly, and shrink when there are too many', () => {
  const T = (n, w) => ({ key: 'k' + n, label: '', kind: 'num', w })
  for (const cols of [[T(1, 20), T(2)], [T(1, 20), T(2, 30)], [T(1), T(2), T(3, 25)], Array.from({ length: 30 }, (_, i) => T(i, 22)), [T(1), ...Array.from({ length: 14 }, (_, i) => T(i, 22))]]) {
    const r = widths(cols, 180); assert.ok(Math.abs(r.w.reduce((a, b) => a + b, 0) - 180) < 1e-6); assert.ok(r.w.every(x => x > 0) && r.fit <= 1 && r.fit > 0)
  }
  assert.equal(widths(Array.from({ length: 30 }, (_, i) => T(i, 22)), 180).fit < 0.3, true)
})

test('lines without amounts can be left out: totals stay and the page says so', () => {
  const d = sampleData('trial-balance', 'Trial balance', ctx); const t = d.tables[0]; const kept = pickRows(t.rows, true)
  assert.equal(kept.left, 1); assert.deepEqual(kept.rows.at(-1), t.rows.at(-1))
  assert.match(hiddenNote(t, D('trial-balance', { hide_zero: true })), /1 line without any amount is not shown/)
  assert.equal(hiddenNote(t, D('trial-balance')), '')
  assert.match(hiddenNote(t, D('trial-balance', { columns: [{ key: 'credit', label: 'x', show: false, w: null }] })), /Not shown: Credit/)
})

test('a total keeps its words when the column they stand in is hidden', () => {
  const t = sampleData('sales-by-item', 'Sales', ctx).tables[0]; const shown = pickColumns(t.columns, { size: 9, columns: [{ key: 'code', label: null, show: false, w: null }] }).shown
  assert.equal(labelled(t.rows.at(-1), t.columns, shown).description, 'Total'); assert.equal(labelled(t.rows[0], t.columns, shown).description, 'Garbage Bag 20x30')
})

const B = (id, x, y, w, h, more = {}) => ({ id, type: 'text', x, y, w, h, text: 'x', size: 9, bold: false, italic: false, align: 'left', color: '#000000', thick: 0.3, ...more })
test('a box that needs more room pushes down what is below it, not what is beside it', () => {
  const band = { height: 30, boxes: [B('a', 0, 0, 80, 10), B('b', 0, 12, 80, 5), B('c', 100, 12, 50, 5), B('line', 0, 20, 150, 1, { type: 'line' })] }
  const at = needs => Object.fromEntries(settle(band, needs).boxes.map(b => [b.id, b.top]))
  assert.deepEqual(at({}), { a: 0, b: 12, c: 12, line: 20 }); assert.equal(settle(band, {}).height, 30)
  assert.deepEqual(at({ a: 25 }), { a: 0, b: 27, c: 12, line: 35 }); assert.equal(settle(band, { a: 25 }).height, 45)
  assert.deepEqual(at({ c: 15 }), { a: 0, b: 12, c: 12, line: 30 })
  assert.deepEqual(at({ a: 3 }), { a: 0, b: 12, c: 12, line: 20 })                  // less text never pulls things up
})
test('boxes placed on top of each other on purpose stay where they are', () => {
  const s = settle({ height: 20, boxes: [B('frame', 0, 0, 80, 20, { type: 'rect' }), B('t', 2, 2, 70, 5)] }, { t: 8 }); assert.deepEqual(s.boxes.map(b => b.top), [0, 2]); assert.equal(s.height, 20)
})

const table = (n, h = 5, more = {}) => ({ head: 6, title: 0, rows: Array(n).fill(h), keep: Array(n).fill(false), ...more })
const count = (pages, t = 0) => pages.flatMap(p => p.pieces).filter(x => x.table === t).reduce((a, x) => a + x.to - x.from, 0)
test('pages: every row exactly once, nothing over the edge', () => {
  for (const n of [0, 1, 40, 41, 42, 400, 1999]) for (const room of [60, 250, 267]) {
    const H = { header: 50, footer: 30, tail: 8, tables: [table(n)] }; const pages = paginate(H, room)
    assert.equal(count(pages), n); let next = 0
    for (const p of pages) {
      let used = p.header ? 50 : 0
      for (const x of p.pieces) { assert.equal(x.from, next); next = x.to; used += 6 + (x.to - x.from) * 5 }
      used += (p.tail ? 8 : 0) + (p.footer ? 30 : 0); assert.ok(used <= room + 0.02, `${n} rows, room ${room}: ${used}`)
    }
    assert.equal(pages.filter(p => p.footer).length, 1); assert.equal(pages.at(-1).footer, true); assert.equal(pages.filter(p => p.header).length, 1); assert.ok(pages.every((p, i) => i === 0 || p.pieces.length || p.tail || p.footer), 'no blank page')
  }
})
test('pages: a heading moves to the next page together with its first line', () => {
  const t = table(20); t.keep[9] = true; const pages = paginate({ header: 0, footer: 0, tail: 0, tables: [t] }, 6 + 10 * 5)          // row 10 would be the last one on the page
  assert.deepEqual(pages.map(p => p.pieces[0]).map(x => [x.from, x.to]), [[0, 9], [9, 19], [19, 20]])
})
test('pages: totals and signatures come right after the table, extra tables last', () => {
  const pages = paginate({ header: 20, footer: 30, tail: 5, tables: [table(3), table(60, 5, { last: true, title: 7 })] }, 120)
  assert.deepEqual([pages[0].pieces.length, pages[0].footer, pages[0].tail, pages[0].later], [1, true, true, [{ table: 1, from: 0, to: 6 }]]); assert.equal(pages.flatMap(p => p.later).reduce((a, x) => a + x.to - x.from, 0), 60)
  assert.equal(pages.flatMap(p => p.pieces).length, 1); assert.deepEqual(pages.slice(1).map(p => p.footer || p.tail), pages.slice(1).map(() => false))
})
test('pages: something taller than a page still prints, and does not hang', () => {
  const pages = paginate({ header: 400, footer: 400, tail: 0, tables: [table(3, 300), table(2)] }, 250); assert.equal(count(pages), 3); assert.equal(count(pages, 1), 2)
})

const wide = (kind, more) => { const d = sampleData(kind, kindLabel(kind), ctx); return { d, a: arrange(kind, D(kind, more), lh, d, 180) } }
test('every kind has example figures, columns that match its rows, and only known fields', () => {
  for (const { key } of KINDS) {
    const { d, a } = wide(key); const f = { ...commonFields({ name: 'X', currency_symbol: 'B$' }, ctx), ...d.fields, title: d.title }
    assert.ok(d.tables.length || key === 'TR', key)
    for (const t of d.tables) for (const r of t.rows) for (const k of Object.keys(r.cells)) assert.ok(t.columns.some(c => c.key === k) || r.cells[k] === '' || ['company', 'cost', 'profit', 'margin', ...(key === 'ST' ? ['price', 'discount', 'amount'] : [])].includes(k), `${key}: no column for ${k}`)
    for (const b of [...a.header.boxes, ...a.footer.boxes]) { assert.deepEqual(unknownFields(b.text, f), [], `${key}: ${b.text}`.slice(0, 80)); assert.ok(b.x >= 0 && b.x + b.w <= 180.01 && b.y >= 0, `${key} ${b.id}`) }
    for (const k of Object.keys(f)) assert.ok(FIELD_NAMES[k], `no name for the field ${k}`)
    assert.ok(!JSON.stringify(d).match(/NaN|undefined|Invalid Date/), key)
  }
})
test('the server and the screens know the same reports and documents', () => {
  const py = readFileSync(new URL('../../backend/printing.py', import.meta.url), 'utf8'); const list = n => [...py.match(new RegExp(`${n} = \\[([^\\]]*)\\]`))[1].matchAll(/'([^']+)'/g)].map(m => m[1])
  assert.deepEqual(new Set([...list('REPORTS'), ...list('DOCUMENTS'), 'RECEIPT']), new Set(KINDS.map(k => k.key))); assert.ok(list('REPORTS').every(isReport) && !list('DOCUMENTS').some(isReport))
})

test('profit & loss prints the same figures the server sent, in the same order', () => {
  const d = { income: [{ code: '4000', name: 'Sales', amount: '1000.10' }], total_income: '900.10', eliminated: '100.00', cogs: [{ code: '5000', name: 'COGS', amount: '-400.05' }], total_cogs: '300.05', eliminated_cost: '100.00', gross_profit: '600.05', expense: [{ code: '6000', name: 'Rent', amount: '-700.00' }], total_expense: '700.00', net_profit: '-99.95' }
  const rows = reportData('profit-loss', 'P', d, ctx).tables[0].rows
  assert.deepEqual(rows.map(r => [r.cells.name, r.cells.amount]), [['Income', undefined], ['Sales', '1,000.10'], ['Total income', '1,000.10'], ['Less sales between the companies', '−100.00'], ['Net income', '900.10'], ['Cost of sales', undefined], ['COGS', '400.05'], ['Total cost of sales', '400.05'],
    ['Less cost of goods sold between the companies', '−100.00'], ['Net cost of sales', '300.05'], ['Gross profit', '600.05'], ['Expenses', undefined], ['Rent', '700.00'], ['Total expenses', '700.00'], ['Net profit', '−99.95']])
})
test('warnings that belong to the figures are always printed', () => {
  const bs = { assets: [], total_assets: 5, liabilities: [], total_liabilities: 0, equity: [{ name: 'Opening Balance Suspense', amount: 5 }], total_equity: 4, balanced: false }
  const r = reportData('balance-sheet', 'B', bs, ctx).remarks; assert.match(r[0], /does not balance/); assert.match(r[1], /Suspense/)
  assert.match(reportData('stock-value', 'S', { rows: [], total: 10, ledger: 9 }, ctx).remarks[0], /^Warning/); assert.match(reportData('trial-balance', 'T', { rows: [], total_debit: 1, total_credit: 2 }, ctx).remarks[0], /not equal/)
})
test('column totals add up to the cent, and people who may not see cost get no cost columns', () => {
  const rows = Array.from({ length: 300 }, (_, i) => ({ code: 'I' + i, description: 'x', qty: 1, base_uom: 'PC', sales: '0.10', cost: '0.07', profit: '0.03' }))
  const t = reportData('sales-by-item', 'S', rows, ctx).tables[0]; assert.equal(t.rows.at(-1).cells.sales, '30.00'); assert.equal(t.rows.at(-1).cells.cost, '21.00')
  const no = reportData('sales-by-item', 'S', rows.map(({ cost, profit, ...r }) => r), ctx).tables[0].columns.map(c => c.key); assert.ok(!no.some(k => ['cost', 'profit', 'margin'].includes(k)))
})

const invoice = { doc_type: 'IV', doc_no: 'IV-1', doc_date: '2026-01-31', status: 'posted', customer_name: 'C', customer_code: 'C1', total: 100, outstanding: 40, terms_days: 30, lines: [{ item_id: 1, item_code: 'A', description: 'a', qty: 2, uom: 'PC', unit_price: 50, discount: 0, amount: 100 }], allocations: [{ doc_no: 'OR-1', doc_date: '2026-02-02', amount: 35 }, { doc_no: 'CN-1', doc_type: 'CN', doc_date: '2026-02-03', amount: 25 }] }
test('an invoice: due date, paid, still owed and its payment history', () => {
  const d = documentData('Invoice', invoice, ctx); assert.equal(d.fields.due_date, '02 Mar 2026'); assert.equal(d.fields.paid, 'B$ 60.00'); assert.equal(d.fields.outstanding, 'B$ 40.00'); assert.deepEqual(d.tables[1].rows.map(r => r.cells.owed), ['65.00', '40.00']); assert.equal(d.stamp, undefined)
  assert.ok(!pickColumns(d.tables[0].columns, D('IV')).shown.some(c => c.key === 'discount'))                       // no discount given, no empty column
})
test('drafts and cancelled documents are stamped, whatever the template', () => {
  assert.equal(documentData('Invoice', { ...invoice, status: 'draft' }, ctx).stamp, 'DRAFT'); assert.equal(documentData('Invoice', { ...invoice, status: 'cancelled' }, ctx).stamp, 'CANCELLED'); assert.equal(documentData('Invoice', { ...invoice, status: 'draft' }, ctx).fields.outstanding, '')
  assert.equal(receiptData({ doc_no: 'CS-1', posted_at: '2026-01-01', status: 'cancelled', total: 1, lines: [], payments: [] }, ctx).stamp, 'VOIDED')
})
test('hiding a discount is mentioned, because the lines no longer add up without it', () => {
  const d = documentData('Invoice', { ...invoice, lines: [{ ...invoice.lines[0], discount: 5, amount: 95 }] }, ctx); assert.match(hiddenNote(d.tables[0], D('IV', { columns: [{ key: 'discount', label: null, show: false, w: null }] })), /Discount/)
})
test('a delivery order printed without prices does not show the total either', () => {
  const off = ['price', 'discount', 'amount'].map(key => ({ key, label: null, show: false, w: null })); const has = a => a.footer.boxes.some(b => b.text.includes('{total}'))
  assert.equal(has(wide('DO').a), true); assert.equal(has(wide('DO', { columns: off }).a), false)
})
test('an opening balance with both accounts and stock prints both', () => {
  const d = documentData('Opening', { doc_type: 'OB', doc_no: 'OB-1', doc_date: '2026-01-01', status: 'posted', total: 0, lines: [{ account_id: 1, account_code: '1', account_name: 'Bank', debit: 5 }, { item_id: 2, item_code: 'A', qty: 1, unit_price: 5, amount: 5 }] }, ctx); assert.equal(d.tables.length, 2); assert.ok(d.tables.every(t => !t.optional), 'neither can be left out')
})
test('a till receipt: change, discount and card reference', () => {
  const r = receiptData({ doc_no: 'CS-1', posted_at: '2026-12-14T10:00:00', cashier: 'N', status: 'posted', total: 12, discount: 1, tendered: 10, change: 3, lines: [{ description: 'Bag', qty: 2, uom: 'PC', unit_price: 6.5, discount: 1, amount: 12 }], payments: [{ name: 'Cash', kind: 'cash', amount: 7 }, { name: 'Card', kind: 'card', amount: 5, reference: '1234' }] }, ctx)
  assert.deepEqual(r.fields.payments.split('\n'), ['You saved||B$ 1.00', 'Cash||B$ 7.00', 'Card (1234)||B$ 5.00', 'Cash received||B$ 10.00', 'Change||B$ 3.00']); assert.equal(r.tables[0].rows[0].cells.item, 'Bag\n2 PC × 6.50 − 1.00')
})
test('example figures in the reports add up', () => {
  for (const k of ['ageing', 'sales-by-item', 'sales-by-customer', 'stock-value']) { const t = sampleData(k, k, ctx).tables[0]; const c = t.columns.filter(x => x.kind === 'num' && !['margin', 'qty', 'items', 'docs'].includes(x.key))
    for (const x of c) assert.equal(t.rows.filter(r => r.kind === 'line').reduce((a, r) => a + (r.cells[x.key] ? cents(r.cells[x.key]) : 0), 0), cents(t.rows.at(-1).cells[x.key]), `${k} ${x.key}`) }
  const tb = sampleData('trial-balance', 't', ctx).tables[0].rows; assert.equal(tb.at(-1).cells.debit, tb.at(-1).cells.credit)
  for (const x of ['debit', 'credit']) assert.equal(tb.slice(0, -1).reduce((a, r) => a + (r.cells[x] ? cents(r.cells[x]) : 0), 0), cents(tb.at(-1).cells[x]), x)
})
