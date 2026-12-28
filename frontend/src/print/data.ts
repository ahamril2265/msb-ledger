/** Turns what the server sends for a report, document or till receipt into the one shape that is printed. No figures are worked out here
 *  except plain column totals. The template preview uses the same functions with example data, so it always has the real columns. */
import type { Col, CompanyInfo, PrintData, PrintTable, Row } from './types'

export interface Ctx { symbol: string; all: boolean; user: string; places: number; from?: string; to?: string }
const n = (v: any) => Number(v || 0)
export const num = (v: any) => { const x = n(v); return (x < 0 ? '−' : '') + Math.abs(x).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }
const some = (v: any) => n(v) ? num(v) : ''
const qty = (v: any) => n(v).toLocaleString('en-US', { maximumFractionDigits: 2 }).replace('-', '−')
export const day = (d: any) => d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : ''
const when = (d: any) => d ? new Date(d).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : ''
const sum = (rows: any[], k: string) => rows.reduce((t, r) => t + Math.round(n(r[k]) * 100), 0) / 100          // in cents: no rounding drift
const text = (key: string, label: string, w?: number, more: Partial<Col> = {}): Col => ({ key, label, kind: 'text', w, ...more })
const fig = (key: string, label: string, w = 25, more: Partial<Col> = {}): Col => ({ key, label, kind: 'num', w, tell: true, ...more })
const co = (c: Ctx): Col[] => c.all ? [text('company', 'Co.', 22)] : []
const line = (cells: Row['cells'], zero = false): Row => ({ kind: 'line', cells, zero })

export function commonFields(company: CompanyInfo, c: Ctx, now = new Date()): Record<string, string> {
  const at = [company.address1, company.address2, [company.city, company.postcode].filter(Boolean).join(' '), company.district !== company.city ? company.district : '', company.country]
  return { company_name: company.name, company_address: at.filter(Boolean).join(', '), company_reg_no: company.reg_no || '', company_tax_no: company.tax_no || '', company_phone: company.phone || '',
    company_email: company.email || '', company_website: company.website || '', today: day(now), printed_by: c.user }
}

// ---------------------------------------------------------------- reports
type Section = [string, any[], any, number]
function sections(list: Section[], after: Record<string, Row[]> = {}): Row[] {
  return list.flatMap(([title, rows, total, sign]) => [
    { kind: 'heading', cells: { name: title } } as Row, ...rows.map(r => line({ code: ['CUSTOMER', 'SUPPLIER'].includes(r.code) ? '' : r.code || '', name: r.name, company: r.company || '', amount: num(sign * n(r.amount)) }, !n(r.amount))),
    { kind: 'total', cells: { name: `Total ${title.toLowerCase()}`, amount: num(total) } } as Row, ...(after[title] || [])])
}
const statementCols = (c: Ctx): Col[] => [text('code', 'Code', 22), text('name', 'Account'), ...co(c), fig('amount', `Amount (${c.symbol})`, 38)]
const reports: Record<string, (d: any, c: Ctx) => { tables: PrintTable[]; remarks?: string[]; fields?: Record<string, string>; asat?: boolean }> = {
  'profit-loss': (d, c) => {
    const less = (label: string, v: any, net: string, total: any): Row[] => n(v) > 0 ? [line({ name: label, amount: num(-n(v)) }), { kind: 'total', cells: { name: net, amount: num(total) } }] : []
    const rows = sections([['Income', d.income, n(d.total_income) + n(d.eliminated), 1], ['Cost of sales', d.cogs, n(d.total_cogs) + n(d.eliminated_cost), -1]], {
      Income: less('Less sales between the companies', d.eliminated, 'Net income', d.total_income), 'Cost of sales': less('Less cost of goods sold between the companies', d.eliminated_cost, 'Net cost of sales', d.total_cogs) })
    rows.push({ kind: 'grand', cells: { name: 'Gross profit', amount: num(d.gross_profit) } }, ...sections([['Expenses', d.expense, d.total_expense, -1]]), { kind: 'grand', cells: { name: 'Net profit', amount: num(d.net_profit) } })
    return { tables: [{ columns: statementCols(c), rows }] }
  },
  'balance-sheet': (d, c) => ({ asat: true,
    tables: [{ columns: statementCols(c), rows: [...sections([['Assets', d.assets, d.total_assets, 1], ['Liabilities', d.liabilities, d.total_liabilities, 1], ['Equity', d.equity, d.total_equity, 1]]),
      { kind: 'grand', cells: { name: 'Liabilities + equity', amount: num(n(d.total_liabilities) + n(d.total_equity)) } }] }],
    remarks: [d.balanced ? '' : 'Warning: this balance sheet does not balance.', d.equity.some((r: any) => /suspense/i.test(r.name) && n(r.amount)) ? '"Opening Balance Suspense" holds the amount by which the opening balances did not balance. It needs the accountant\'s review.' : ''] }),
  'trial-balance': (d, c) => ({ asat: true,
    tables: [{ columns: [...co(c), text('code', 'Code', 24), text('name', 'Account'), fig('debit', 'Debit', 32), fig('credit', 'Credit', 32)],
      rows: [...d.rows.map((r: any) => line({ company: r.company || '', code: r.code, name: r.name, debit: some(r.debit), credit: some(r.credit) }, !n(r.debit) && !n(r.credit))),
        { kind: 'grand', cells: { name: 'Totals', debit: num(d.total_debit), credit: num(d.total_credit) } }] }],
    remarks: [n(d.total_debit).toFixed(2) === n(d.total_credit).toFixed(2) ? '' : 'Warning: debits and credits are not equal.'] }),
  ageing: (d, c) => {
    const B = ['current', 'd30', 'd60', 'd90', 'brought_forward', 'balance']; const L = ['0–30 days', '31–60', '61–90', 'Over 90', 'Brought forward', 'Total']
    const cells = (r: any, f: (v: any) => string) => Object.fromEntries(B.map(k => [k, k === 'balance' ? num(r[k]) : f(r[k])]))
    return { asat: true, tables: [{ columns: [text('name', d.party === 'customer' ? 'Customer' : 'Supplier'), ...co(c), ...B.map((k, i) => fig(k, L[i], 22))],
      rows: [...d.rows.map((r: any) => line({ name: r.name, company: r.company || '', ...cells(r, some) }, B.every(k => !n(r[k])))), { kind: 'grand', cells: { name: 'Total', ...cells(d.totals, num) } }] }] }
  },
  'sales-by-item': (d, c) => {
    const cost = d.some((r: any) => r.cost != null); const pct = (p: any, s: any) => n(s) ? Math.round(n(p) / n(s) * 100) + '%' : ''          // roles that may not see cost never receive it
    const s = sum(d, 'sales'), k = sum(d, 'cost'), p = sum(d, 'profit')
    return { tables: [{ columns: [text('code', 'Item', 26), text('description', 'Description'), ...co(c), fig('qty', 'Qty sold', 20), text('unit', 'Unit', 14), fig('sales', 'Sales'), ...(cost ? [fig('cost', 'Cost'), fig('profit', 'Profit'), fig('margin', 'Margin', 15)] : [])],
      rows: [...d.map((r: any) => line({ code: r.code, description: r.description, company: r.company || '', qty: qty(r.qty), unit: r.base_uom || '', sales: num(r.sales), cost: num(r.cost), profit: num(r.profit), margin: pct(r.profit, r.sales) }, !n(r.sales) && !n(r.cost))),
        { kind: 'grand', cells: { code: 'Total', sales: num(s), cost: num(k), profit: num(p), margin: pct(p, s) } }] }] }
  },
  'sales-by-customer': (d, c) => ({ tables: [{ columns: [text('customer', 'Customer'), ...co(c), fig('docs', 'Documents', 24), fig('sales', 'Sales', 34)],
    rows: [...d.map((r: any) => line({ customer: r.customer, company: r.company || '', docs: String(r.docs), sales: num(r.sales) }, !n(r.sales))), { kind: 'grand', cells: { customer: 'Total', docs: String(d.reduce((t: number, r: any) => t + n(r.docs), 0)), sales: num(sum(d, 'sales')) } }] }] }),
  'stock-value': (d, c) => ({ tables: [{ columns: [...co(c), text('group', 'Category'), fig('items', 'Items', 24), fig('value', 'Value', 36)],
    rows: [...d.rows.map((r: any) => line({ company: r.company || '', group: r.item_group || 'No category', items: String(r.items), value: num(r.value) }, !n(r.value))), { kind: 'grand', cells: { group: 'Total', value: num(d.total) } }] }],
    fields: { period: `As at ${day(new Date())}` }, remarks: [ledgerCheck(d.total, d.ledger, c)] }),
  'stock-by-location': (d, c) => {
    const one = !!d.location_id
    return { asat: true, fields: { filter: [one ? `${d.locations[0]?.name} only` : '', d.category || ''].filter(Boolean).join(' · ') },
      tables: [{ empty: 'No stock here on this date.', columns: [...co(c), text('code', 'Item', 26), text('description', 'Description'), ...d.locations.map((l: any) => fig(`loc_${l.id}`, (c.all ? `${l.company} · ` : '') + l.name, 22, { group: 'locations' })),
        ...(one ? [] : [fig('qty', 'Total', 20)]), text('unit', 'Unit', 14), fig('value', 'Value', 26)],
        rows: [...d.rows.map((r: any) => line({ company: r.company || '', code: r.code, description: r.description, qty: qty(r.qty), unit: r.base_uom || '', value: num(r.value), ...Object.fromEntries(d.locations.map((l: any) => [`loc_${l.id}`, r.at[l.id] ? qty(r.at[l.id].qty) : ''])) }, !n(r.qty) && !n(r.value))),
          ...(d.rows.length ? [{ kind: 'grand', cells: { description: 'Value at each location', value: num(d.total), ...Object.fromEntries(d.locations.map((l: any) => [`loc_${l.id}`, num(l.value)])) } } as Row] : [])] }],
      remarks: [ledgerCheck(d.all_stock, d.ledger, c)] }
  },
  'customer-statement': statement, 'supplier-statement': statement,
  'pos-shifts': d => {
    const paid = (s: any, kind: string) => num(Object.values(s.by_paytype as Record<string, any>).filter(p => p.kind === kind).reduce((t, p) => t + n(p.total), 0))
    return { fields: { period: `Printed ${day(new Date())}` }, tables: [{ empty: 'No shifts yet.', columns: [text('shift', 'Shift', 22), text('location', 'Sells from', 24, { off: true }), text('cashier', 'Cashier'), text('opened', 'Opened', 32), text('closed', 'Closed', 32), fig('sales', 'Sales', 14), fig('cash', 'Cash', 21), fig('card', 'Card', 21),
      fig('online', 'Online', 21), fig('expected', 'Expected cash', 23), fig('counted', 'Counted', 21), fig('difference', 'Over / short', 21), text('note', 'Note', 30, { off: true })],
      rows: d.map((s: any) => line({ shift: s.shift_no, location: s.location || '', cashier: s.cashier || '', opened: when(s.opened_at), closed: s.closed_at ? when(s.closed_at) : 'open', sales: String(s.sales), cash: paid(s, 'cash'), card: paid(s, 'card'), online: paid(s, 'online'),
        expected: num(s.expected_cash), counted: s.closed_at ? num(s.counted_cash) : '', difference: s.closed_at ? (n(s.difference) > 0 ? '+' : '') + num(s.difference) : '', note: s.note || '' }, !n(s.sales) && !n(s.difference))) }] }
  },
}
const ledgerCheck = (a: any, b: any, c: Ctx) => n(a).toFixed(2) === n(b).toFixed(2) ? `Agrees with the stock account in the ledger: ${c.symbol} ${num(b)}.` : `Warning: all stock is worth ${c.symbol} ${num(a)}, but the stock account in the ledger shows ${c.symbol} ${num(b)}.`
function statement(d: any, c: Ctx) {
  const cust = d.kind === 'customer'
  return { fields: { ...party(d.party), balance_label: cust ? 'Balance due' : 'We owe', closing: `${c.symbol} ${num(d.closing)}`, opening: `${c.symbol} ${num(d.opening)}`, period: `${day(d.from)} to ${day(d.to)}` },
    tables: [{ columns: [text('date', 'Date', 23), text('doc_no', 'Document', 24), text('type', 'Type'), text('reference', 'Reference', 30), text('matched', 'Matched with', 46), fig('increase', cust ? 'Charged' : 'Billed'), fig('decrease', 'Paid / credited'), fig('balance', 'Balance'), fig('outstanding', 'Still owed', 24)],
      rows: [{ ...line({ type: 'Balance brought forward', balance: num(d.opening) }), tag: true }, ...d.rows.map((r: any) => line({ date: day(r.doc_date), doc_no: r.doc_no, type: r.label, reference: r.reference && r.reference !== 'DEMO' ? r.reference : '', matched: r.matched || '', increase: some(r.increase),
        decrease: some(r.decrease), balance: num(r.balance), outstanding: r.outstanding == null ? '' : n(r.outstanding) > 0 ? num(r.outstanding) : 'paid' }, !n(r.increase) && !n(r.decrease))), { kind: 'grand', cells: { type: 'Closing balance', balance: num(d.closing) } } as Row] }] }
}
const party = (p: any) => ({ party_code: p?.code || '', party_name: p?.name || '', party_address: [p?.address, p?.city].filter(Boolean).join(', '), party_phone: p?.phone || '' })

export function reportData(kind: string, title: string, d: any, c: Ctx): PrintData {
  const r = reports[kind === 'ageing-ap' ? 'ageing' : kind](d, c)
  const period = r.asat ? `As at ${day(d.as_at || c.to || new Date())}` : `${day(c.from)} to ${day(c.to)}`
  return { title, fields: { period, filter: '', ...r.fields }, tables: r.tables, remarks: (r.remarks || []).filter(Boolean) }
}

// ---------------------------------------------------------------- documents
const addDays = (d: string, k: number) => { const x = new Date(d); x.setDate(x.getDate() + k); return x }
export function documentData(title: string, d: any, c: Ctx): PrintData {
  const t = d.doc_type; const sym = (v: any) => `${c.symbol} ${num(v)}`; const posted = d.status === 'posted'; const bill = ['IV', 'DN', 'PI'].includes(t); const pay = ['OR', 'PV'].includes(t)
  const isST = t === 'ST'; const showPlace = d.location_name && (isST || (c.places > 1 && !['JE', 'OB'].includes(t))); const tables: PrintTable[] = []; const alloc = d.allocations || []
  const entries = ['JE', 'OB'].includes(t) ? d.lines.filter((l: any) => l.account_id && !l.item_id) : []
  const goods = ['JE', 'OB'].includes(t) ? d.lines.filter((l: any) => l.item_id) : pay || t === 'TR' ? [] : d.lines
  const settled = (label: string): PrintTable => ({ title: label, optional: !!label, empty: posted ? 'Kept on account, not matched to an invoice.' : 'Not posted yet.', columns: [text('doc_no', t === 'PV' ? 'Bill' : 'Invoice'), { ...text('date', 'Date', 28), kind: 'date' }, text('their_ref', 'Reference', 36, { off: true }), fig('doc_total', 'Invoice total', 34), fig('amount', 'Paid by this', 34)],
    rows: alloc.map((a: any) => line({ doc_no: a.doc_no, date: day(a.doc_date), their_ref: a.reference || '', doc_total: num(a.doc_total), amount: num(a.amount) })) })
  if (entries.length) tables.push({ columns: [text('code', 'Code', 24), text('name', 'Account'), text('description', 'Description'), fig('debit', 'Debit', 30), fig('credit', 'Credit', 30)],
    rows: [...entries.map((l: any) => line({ code: l.account_code, name: l.account_name, description: l.description || '', debit: some(l.debit), credit: some(l.credit) })), { kind: 'grand', cells: { name: 'Total', debit: num(sum(entries, 'debit')), credit: num(sum(entries, 'credit')) } }] })
  if (goods.length || (!entries.length && !pay && t !== 'TR')) {
    const off = goods.some((l: any) => n(l.discount))
    tables.push({ empty: 'No lines.', columns: [text('no', 'No.', 9, { off: true }), text('code', 'Item', 26), text('description', 'Description'), fig('qty', 'Qty', 17, { tell: false }), text('unit', 'Unit', 15),
      ...(isST ? [] : [fig('price', 'Unit price', 23, { tell: false }), fig('discount', 'Discount', 20, { off: !off, tell: off }), fig('amount', 'Amount', 27, { tell: false })])],
      rows: goods.map((l: any, i: number) => line({ no: String(i + 1), code: l.item_code || l.account_code || '', description: l.description || '', qty: qty(l.qty), unit: l.uom || '', price: num(l.unit_price), discount: some(l.discount), amount: num(l.amount) })) })
  }
  if (pay) tables.push(settled(''))
  if (bill && posted && alloc.length) {
    let owed = n(d.total)
    tables.push({ title: 'Payment history', optional: true, columns: [{ ...text('date', 'Date', 28), kind: 'date' }, text('doc_no', t === 'PI' ? 'Payment' : 'Receipt'), text('method', 'Method', 36), text('reference', 'Reference', 32), fig('amount', 'Amount', 28), fig('owed', 'Still owed', 28)],
      rows: alloc.map((a: any) => { owed = Math.round((owed - n(a.amount)) * 100) / 100; return line({ date: day(a.doc_date), doc_no: a.doc_no + (a.doc_type === 'CN' ? ' (credit note)' : ''), method: a.method || '', reference: a.reference || '', amount: num(a.amount), owed: num(owed) }) }) })
  }
  if (t === 'CN' && posted && alloc.length) tables.push(settled('Applied to'))
  const paid = bill && posted ? n(d.total) - n(d.outstanding) : 0; const spare = d.unapplied != null && posted ? n(d.unapplied) : 0; const terms = n(d.terms_days); const method = ['OR', 'PV', 'TR'].includes(t) ? d.bank_account_name || '' : ''
  return { title, tables, remarks: [], stamp: d.status === 'draft' ? 'DRAFT' : d.status === 'cancelled' ? 'CANCELLED' : undefined,
    sums: isST || entries.length ? undefined : [pay ? 'Amount||{total}' : 'Total||{total}', bill ? 'Paid||{paid}\nOutstanding||{outstanding}' : '', pay || t === 'CN' ? 'Not yet matched||{unmatched}' : ''].filter(Boolean).join('\n'),      // empty ones are left out when printing
    fields: { doc_no: d.doc_no, doc_date: day(d.doc_date), due_date: bill && terms ? day(addDays(d.doc_date, terms)) : '', reference: d.reference && d.reference !== 'DEMO' ? d.reference : '', source_no: d.source_no || '', description: d.description || '',
      party_label: d.customer_name ? 'Customer' : d.supplier_name ? 'Supplier' : '', ...party({ code: d.customer_code || d.supplier_code, name: d.customer_name || d.supplier_name, address: d.party_address, city: d.party_city, phone: d.party_phone }),
      account_label: !method ? '' : t === 'TR' ? 'From account' : t === 'OR' ? 'Received in' : 'Paid from', method, account_to: t === 'TR' ? d.to_account_name || '' : '',
      location_label: !showPlace ? '' : isST ? 'Moved from' : 'Stock location', location_from: showPlace ? d.location_name : '', location_to: d.to_location_name || '', created_by: d.created_by_name || '',
      total: sym(d.total), paid: paid ? sym(paid) : '', outstanding: bill && posted ? sym(d.outstanding) : '', unmatched: spare ? sym(spare) : '' } }
}

// ---------------------------------------------------------------- till receipts
export function receiptData(r: any, c: Ctx): PrintData {
  const sym = (v: any) => `${c.symbol} ${num(v)}`; const cash = r.payments.some((p: any) => p.kind === 'cash')
  return { title: 'Cash sale', remarks: [], stamp: r.status === 'cancelled' ? 'VOIDED' : undefined,
    fields: { doc_no: r.doc_no, date_time: new Date(r.posted_at).toLocaleString('en-GB'), cashier: r.cashier || '', party_name: r.customer || '', shift: r.shift_no || '', total: sym(r.total), saved: n(r.discount) > 0 ? sym(r.discount) : '',
      cash_received: cash ? sym(r.tendered) : '', change: cash ? sym(r.change) : '',
      payments: [n(r.discount) > 0 ? `You saved||${sym(r.discount)}` : '', ...r.payments.map((p: any) => `${p.name}${p.reference ? ` (${p.reference})` : ''}||${sym(p.amount)}`), cash ? `Cash received||${sym(r.tendered)}\nChange||${sym(r.change)}` : ''].filter(Boolean).join('\n') },
    tables: [{ columns: [text('code', 'Item code', 16, { off: true }), text('item', 'Item, quantity and price'), fig('amount', 'Amount', 17, { tell: false })],
      rows: r.lines.map((l: any) => line({ code: l.code || '', item: `${l.description}\n${qty(l.qty)} ${l.uom} × ${num(l.unit_price)}${n(l.discount) ? ` − ${num(l.discount)}` : ''}`, amount: num(l.amount) })) }] }
}

/** Names of the fields that can be put into a text box, for the designer's list. */
export const FIELD_NAMES: Record<string, string> = {
  title: 'Title', doc_no: 'Document number', doc_date: 'Date', due_date: 'Due date', reference: 'Reference', source_no: 'Made from document', description: 'Description', party_label: '"Customer" or "Supplier"', party_code: 'Their code',
  party_name: 'Their name', party_address: 'Their address', party_phone: 'Their phone', total: 'Total', paid: 'Paid so far', outstanding: 'Still to pay', unmatched: 'Not yet matched', method: 'Bank or cash account', account_label: '"Received in" or "Paid from"', location_label: '"Moved from" or "Stock location"', account_to: 'To account',
  location_from: 'Stock location', location_to: 'Moved to', created_by: 'Entered by', period: 'Period or date', filter: 'Selection', closing: 'Closing balance', opening: 'Balance brought forward', balance_label: '"Balance due" or "We owe"',
  date_time: 'Date and time', cashier: 'Cashier', shift: 'Shift number', payments: 'Payments and change', cash_received: 'Cash received', change: 'Change', saved: 'Discount given',
  company_name: 'Company name', company_address: 'Company address', company_reg_no: 'Registration number', company_tax_no: 'Tax number', company_phone: 'Company phone', company_email: 'Company email', company_website: 'Company website',
  today: 'Printed on', printed_by: 'Printed by',
}

// ---------------------------------------------------------------- example data for the template preview (made up; same shape as the server's)
export const SAMPLE_COMPANY: CompanyInfo = { name: 'Your Company', currency_symbol: 'B$' }
const acc = (code: string, name: string, amount: number) => ({ code, name, amount })
export function sampleData(kind: string, title: string, c: Ctx): PrintData {
  const base = { ...c, all: false, places: 2, from: '2026-01-01', to: '2026-12-31' }
  if (kind === 'RECEIPT') return receiptData({ doc_no: 'CS-00012', posted_at: '2026-12-14T10:42:00', cashier: 'Example Cashier', customer: 'Example Customer', shift_no: 'SH-00003', status: 'posted', total: 13.5, discount: 0.5, tendered: 20, change: 6.5,
    lines: [{ code: 'A101', description: 'Garbage Bag 20x30', qty: 2, uom: 'PKT', unit_price: 5, discount: 0.5, amount: 9.5 }, { code: 'A205', description: 'Paper Cups 8oz', qty: 1, uom: 'PKT', unit_price: 4, discount: 0, amount: 4 }], payments: [{ name: 'Cash', kind: 'cash', amount: 13.5 }] }, base)
  const who = { customer_code: 'C001', customer_name: 'Example Customer Sdn Bhd', party_address: 'Unit 5, Example Business Park', party_city: 'Bandar Seri Begawan', party_phone: '222 0000' }
  const R: Record<string, any> = {
    'profit-loss': { income: [acc('4000', 'Sales', 48250), acc('4100', 'Delivery income', 640), acc('4200', 'Other income', 0)], total_income: 48890, eliminated: 0, cogs: [acc('5000', 'Cost of goods sold', -31420.5)], total_cogs: 31420.5, eliminated_cost: 0, gross_profit: 17469.5,
      expense: [acc('6000', 'Rent', -6000), acc('6100', 'Salaries', -7200), acc('6200', 'Electricity & water', -845.2)], total_expense: 14045.2, net_profit: 3424.3 },
    'balance-sheet': { assets: [acc('1000', 'Cash on hand', 850), acc('1100', 'Bank', 22140.3), acc('1200', 'Trade debtors', 8420), acc('1300', 'Stock', 15230)], total_assets: 46640.3, liabilities: [acc('2000', 'Trade creditors', 6216)], total_liabilities: 6216,
      equity: [acc('3000', 'Capital', 37000), acc('', 'Profit for the year', 3424.3)], total_equity: 40424.3, balanced: true },
    'trial-balance': { rows: [['1000', 'Cash on hand', 850, 0], ['1100', 'Bank', 22140.3, 0], ['1200', 'Trade debtors', 8420, 0], ['1300', 'Stock', 15230, 0], ['1900', 'Deposits', 0, 0], ['2000', 'Trade creditors', 0, 6216], ['3000', 'Capital', 0, 37000], ['4000', 'Sales', 0, 48890], ['5000', 'Cost of goods sold', 31420.5, 0], ['6000', 'Expenses', 14045.2, 0]]
      .map(([code, name, debit, credit]) => ({ code, name, debit, credit })), total_debit: 92106, total_credit: 92106 },
    ageing: { party: 'customer', rows: [{ name: 'Example Customer Sdn Bhd', current: 3200, d30: 1150, balance: 4350 }, { name: 'Second Customer', d60: 820, d90: 1250, balance: 2070 }, { name: 'Third Customer', current: 2000, balance: 2000 }, { name: 'Paid-up Customer', balance: 0 }],
      totals: { current: 5200, d30: 1150, d60: 820, d90: 1250, brought_forward: 0, balance: 8420 } },
    'sales-by-item': [['A101', 'Garbage Bag 20x30', 320, 1600, 1040], ['A205', 'Paper Cups 8oz', 210, 840, 588], ['B310', 'Vinyl Gloves L', 95, 1140, 779]].map(([code, description, q, sales, cost]: any) => ({ code, description, qty: q, base_uom: 'PKT', sales, cost, profit: sales - cost })),
    'sales-by-customer': [{ customer: 'Example Customer Sdn Bhd', docs: 14, sales: 12850 }, { customer: 'Second Customer', docs: 6, sales: 4120 }, { customer: 'Third Customer', docs: 3, sales: 2000 }],
    'stock-value': { rows: [{ item_group: 'Packaging', items: 42, value: 9230 }, { item_group: 'Cleaning', items: 18, value: 4120 }, { item_group: 'Gloves', items: 7, value: 1880 }], total: 15230, ledger: 15230 },
    'stock-by-location': { as_at: '2026-12-31', locations: [{ id: 1, name: 'Main', value: 1140 }, { id: 2, name: 'Shop', value: 262.5 }], rows: [{ id: 1, code: 'A101', description: 'Garbage Bag 20x30', base_uom: 'PKT', at: { 1: { qty: 120 }, 2: { qty: 30 } }, qty: 150, value: 487.5 },
      { id: 2, code: 'B310', description: 'Vinyl Gloves L', base_uom: 'BOX', at: { 1: { qty: 90 }, 2: { qty: 22 } }, qty: 112, value: 915 }], total: 1402.5, all_stock: 1402.5, ledger: 1402.5 },
    'customer-statement': { kind: 'customer', party: { code: 'C001', name: who.customer_name, address: who.party_address, city: who.party_city }, from: '2026-01-01', to: '2026-12-31', opening: 500, closing: 1350, rows: [
      { doc_date: '2026-11-04', doc_no: 'IV-00031', label: 'Invoice', reference: 'PO 7781', matched: 'OR-00018 (500.00)', increase: 1150, balance: 1650, outstanding: 650 }, { doc_date: '2026-11-20', doc_no: 'OR-00018', label: 'Customer receipt', reference: 'Cheque 1002', matched: 'IV-00031 (500.00)', decrease: 1000, balance: 650, outstanding: null },
      { doc_date: '2026-12-02', doc_no: 'IV-00040', label: 'Invoice', increase: 700, balance: 1350, outstanding: 700 }] },
    'pos-shifts': [{ shift_no: 'SH-00003', cashier: 'Example Cashier', location: 'Shop', opened_at: '2026-12-14T08:55:00', closed_at: '2026-12-14T18:05:00', sales: 46, by_paytype: { a: { kind: 'cash', total: 412.5 }, b: { kind: 'card', total: 180 } }, expected_cash: 512.5, counted_cash: 512, difference: -0.5, note: 'Coins short' }],
  }
  R['ageing-ap'] = { ...R.ageing, party: 'supplier' }; R['supplier-statement'] = { ...R['customer-statement'], kind: 'supplier' }
  if (kind in R) return reportData(kind, title, R[kind], base)
  const pay = ['OR', 'PV'].includes(kind); const buy = ['PO', 'GR', 'PI', 'PV'].includes(kind); const inner = ['JE', 'TR', 'AJ', 'ST', 'OB'].includes(kind); const bill = ['IV', 'DN', 'PI'].includes(kind)
  const goods = [{ item_id: 1, item_code: 'A101', description: 'Garbage Bag 20x30', qty: 20, uom: 'PKT', unit_price: 5, discount: 0, amount: 100 }, { item_id: 2, item_code: 'B310', description: 'Vinyl Gloves L', qty: 4, uom: 'BOX', unit_price: 12, discount: 3, amount: 45 }]
  return documentData(title, { doc_type: kind, doc_no: `${kind}-00031`, doc_date: '2026-12-14', status: 'posted', reference: 'PO 7781', source_no: ['IV', 'DO', 'GR', 'PI'].includes(kind) ? 'SO-00012' : '', description: kind === 'JE' ? 'December electricity' : 'Monthly supplies', total: 145, outstanding: 95, unapplied: 0, terms_days: 30,
    ...(inner ? {} : buy ? { supplier_code: 'S001', supplier_name: 'Example Supplier Sdn Bhd', party_address: '12 Example Industrial Road', party_phone: '233 0000' } : who), bank_account_name: 'Bank', to_account_name: 'Cash on hand', location_name: 'Main', to_location_name: kind === 'ST' ? 'Shop' : '', created_by_name: 'Example Person',
    lines: ['JE', 'OB'].includes(kind) ? [{ account_id: 1, account_code: '6200', account_name: 'Electricity & water', description: 'December bill', debit: 145 }, { account_id: 2, account_code: '2100', account_name: 'Accruals', description: 'December bill', credit: 145 }] : pay || kind === 'TR' ? [] : goods,
    allocations: pay ? [{ doc_no: buy ? 'PI-00009' : 'IV-00031', doc_date: '2026-12-14', doc_total: 145, amount: 145 }] : bill ? [{ doc_no: buy ? 'PV-00004' : 'OR-00018', doc_type: 'OR', doc_date: '2026-12-20', method: 'Bank', reference: 'Cheque 1002', amount: 50 }] : [] }, base)
}
