import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Alert, Badge, Button, Grid, Group, NavLink, Paper, Table, Text, Title } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { IconPrinter } from '@tabler/icons-react'
import { api } from '../api'
import { useApp, fmtDate, qty, DOC_NAMES } from '../app-context'
import { CustomerSelect, SupplierSelect } from '../components/Pickers'

const REPORTS: { key: string; label: string; perm: string; dates?: string; q?: string; api?: string; party?: string }[] = [
  { key: 'profit-loss', label: 'Profit & loss', perm: 'accounting', dates: 'range' },
  { key: 'balance-sheet', label: 'Balance sheet', perm: 'accounting', dates: 'asat' },
  { key: 'trial-balance', label: 'Trial balance', perm: 'accounting', dates: 'asat' },
  { key: 'ageing', label: 'Who owes us (debtor ageing)', perm: 'accounting', q: 'party=customer' },
  { key: 'ageing-ap', label: 'What we owe (creditor ageing)', perm: 'accounting', api: 'ageing', q: 'party=supplier' },
  { key: 'sales-by-item', label: 'Sales & profit by item', perm: 'reports_sales', dates: 'range' },
  { key: 'sales-by-customer', label: 'Sales by customer', perm: 'reports_sales', dates: 'range' },
  { key: 'stock-value', label: 'Stock value', perm: 'reports_stock' },
  { key: 'customer-statement', label: 'Customer statement', perm: 'receipts', dates: 'range', party: 'customer' },
  { key: 'pos-shifts', label: 'POS shifts & cash counts', perm: 'accounting' },
  { key: 'supplier-statement', label: 'Supplier statement', perm: 'accounting', dates: 'range', party: 'supplier' },
]
const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : ''
/** First day of the current financial year (the company may start its year in a month other than January). */
const yearStart = (startMonth = 1) => {
  const t = new Date(); const y = t.getMonth() + 1 >= startMonth ? t.getFullYear() : t.getFullYear() - 1
  return `${y}-${String(startMonth).padStart(2, '0')}-01`
}

export default function Reports() {
  const { name } = useParams(); const nav = useNavigate(); const { me, can, companyId, company, money, tick } = useApp()
  const list = REPORTS.filter(r => can(r.perm)).map(r => r.key === 'sales-by-item' && !me!.sees_cost ? { ...r, label: 'Sales by item' } : r)
  const rep = list.find(r => r.key === name) || list[0]
  const [partyId, setPartyId] = useState<number | null>(Number(new URLSearchParams(window.location.search).get('party')) || null)
  const [from, setFrom] = useState(yearStart(company?.fiscal_year_start)); const [to, setTo] = useState(iso(new Date())); const [loaded, setLoaded] = useState<{ k: string; d: any } | null>(null)
  const lastKey = useRef('')
  const data = loaded && loaded.k === rep?.key ? loaded.d : null      // never draw one report with another one's figures
  useEffect(() => {
    if (!rep) return
    const p = new URLSearchParams(rep.q || '')
    if (rep.dates === 'range') { p.set('date_from', from); p.set('date_to', to) }
    if (rep.dates === 'asat') p.set('as_at', to)
    if (companyId === 'ALL') p.set('company', 'ALL')
    if (rep.party) { if (!partyId || companyId === 'ALL') return; p.set('party_id', String(partyId)) }
    const key = `${rep.api || rep.key}?${p}`
    if (key !== lastKey.current) { setLoaded(null); lastKey.current = key }      // a background refresh reloads in place
    api(`/reports/${key}`, { quiet: true }).then(d => { if (lastKey.current === key) setLoaded({ k: rep.key, d }) }).catch(() => {})
  }, [rep?.key, from, to, companyId, partyId, tick])
  if (!rep) return <Alert>No reports available for your role.</Alert>
  const all = companyId === 'ALL'
  return (
    <Grid>
      <Grid.Col span={{ base: 12, md: 3 }} className="no-print">
        <Paper withBorder radius="md" p="xs">{list.map(r => <NavLink key={r.key} label={r.label} active={r.key === rep.key} onClick={() => nav('/reports/' + r.key)} style={{ borderRadius: 8 }} />)}</Paper>
      </Grid.Col>
      <Grid.Col span={{ base: 12, md: 9 }}>
        <Group justify="space-between" mb="md" align="flex-end">
          <div><Title order={2}>{rep.label}</Title><Text c="dimmed">{all ? 'Rockwin + Mustawa combined' : company?.name}</Text></div>
          <Group className="no-print" align="flex-end">
            {rep.party === 'customer' && <CustomerSelect label="Customer" w={300} value={partyId} onChange={id => setPartyId(id)} />}
            {rep.party === 'supplier' && <SupplierSelect label="Supplier" w={300} value={partyId} onChange={id => setPartyId(id)} />}
            {rep.dates === 'range' && <DateInput label="From" valueFormat="DD MMM YYYY" value={new Date(from)} onChange={d => setFrom(iso(d) || yearStart(company?.fiscal_year_start))} w={150} />}
            {rep.dates && <DateInput label={rep.dates === 'range' ? 'To' : 'As at'} valueFormat="DD MMM YYYY" value={new Date(to)} onChange={d => setTo(iso(d) || iso(new Date()))} w={150} />}
            <Button variant="default" leftSection={<IconPrinter size={16} />} onClick={() => window.print()}>Print</Button>
          </Group>
        </Group>
        <Paper withBorder radius="md" p="md">{rep.party && companyId === 'ALL' ? <Alert>Choose one company at the top for a statement.</Alert> : rep.party && !partyId ? <Text c="dimmed">Choose a {rep.party} above.</Text> : data ? <Body k={rep.key} d={data} money={money} all={all} /> : <Text c="dimmed">Loading…</Text>}</Paper>
      </Grid.Col>
    </Grid>
  )
}

function Section({ title, rows, total, money, sign = 1, all }: any) {
  return (
    <>
      <Table.Tr><Table.Td colSpan={3} pt="md"><Text fw={700}>{title}</Text></Table.Td></Table.Tr>
      {rows.map((r: any, i: number) => <Table.Tr key={i}><Table.Td c="dimmed" w={130}>{r.code}</Table.Td><Table.Td>{r.name}{all && r.company ? <Text span size="xs" c="dimmed"> · {r.company}</Text> : null}</Table.Td><Table.Td className="num">{money(sign * Number(r.amount), { symbol: false })}</Table.Td></Table.Tr>)}
      <Table.Tr><Table.Td /><Table.Td fw={600}>Total {title.toLowerCase()}</Table.Td><Table.Td className="num" fw={700} style={{ borderTop: '1px solid #ddd' }}>{money(total)}</Table.Td></Table.Tr>
    </>
  )
}

function Body({ k, d, money, all }: { k: string; d: any; money: any; all: boolean }) {
  const nav = useNavigate()
  if (k === 'profit-loss') return (
    <Table verticalSpacing={3}><Table.Tbody>
      <Section title="Income" rows={d.income} total={Number(d.total_income) + Number(d.eliminated)} money={money} all={all} />
      {Number(d.eliminated) > 0 && <Table.Tr><Table.Td /><Table.Td c="dimmed">Less sales between Rockwin and Mustawa</Table.Td><Table.Td className="num">−{money(d.eliminated, { symbol: false })}</Table.Td></Table.Tr>}
      {Number(d.eliminated) > 0 && <Table.Tr><Table.Td /><Table.Td fw={600}>Net income</Table.Td><Table.Td className="num" fw={600}>{money(d.total_income)}</Table.Td></Table.Tr>}
      <Section title="Cost of sales" rows={d.cogs} total={Number(d.total_cogs) + Number(d.eliminated_cost || 0)} money={money} sign={-1} all={all} />
      {Number(d.eliminated_cost) > 0 && <Table.Tr><Table.Td /><Table.Td c="dimmed">Less cost of goods sold between Rockwin and Mustawa</Table.Td><Table.Td className="num">−{money(d.eliminated_cost, { symbol: false })}</Table.Td></Table.Tr>}
      {Number(d.eliminated_cost) > 0 && <Table.Tr><Table.Td /><Table.Td fw={600}>Net cost of sales</Table.Td><Table.Td className="num" fw={600}>{money(d.total_cogs)}</Table.Td></Table.Tr>}
      <Table.Tr><Table.Td /><Table.Td fw={700}>Gross profit</Table.Td><Table.Td className="num" fw={700}>{money(d.gross_profit)}</Table.Td></Table.Tr>
      <Section title="Expenses" rows={d.expense} total={d.total_expense} money={money} sign={-1} all={all} />
      <Table.Tr><Table.Td /><Table.Td><Text fw={800} size="lg">Net profit</Text></Table.Td><Table.Td className="num"><Text fw={800} size="lg" c={Number(d.net_profit) < 0 ? 'red' : undefined}>{money(d.net_profit)}</Text></Table.Td></Table.Tr>
    </Table.Tbody></Table>)
  if (k === 'balance-sheet') return (
    <>
      <Group justify="flex-end">{d.balanced ? <Badge color="teal" variant="light">Balances: assets = liabilities + equity</Badge> : <Badge color="red">Does not balance</Badge>}</Group>
      <Table verticalSpacing={3}><Table.Tbody>
        <Section title="Assets" rows={d.assets} total={d.total_assets} money={money} all={all} />
        <Section title="Liabilities" rows={d.liabilities} total={d.total_liabilities} money={money} all={all} />
        <Section title="Equity" rows={d.equity} total={d.total_equity} money={money} all={all} />
        <Table.Tr><Table.Td /><Table.Td fw={700}>Liabilities + equity</Table.Td><Table.Td className="num" fw={700}>{money(Number(d.total_liabilities) + Number(d.total_equity))}</Table.Td></Table.Tr>
      </Table.Tbody></Table>
      {d.equity.some((r: any) => /suspense/i.test(r.name)) && <Alert mt="md" variant="light">"Opening Balance Suspense" holds the amount by which the old system's books did not balance at import. It needs the accountant's review.</Alert>}
    </>)
  if (k === 'trial-balance') return (
    <Table verticalSpacing={3} fz="sm">
      <Table.Thead><Table.Tr>{all && <Table.Th>Co.</Table.Th>}<Table.Th>Code</Table.Th><Table.Th>Account</Table.Th><Table.Th className="num">Debit</Table.Th><Table.Th className="num">Credit</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>{d.rows.map((r: any, i: number) => <Table.Tr key={i} className={all ? '' : 'clickable'} onClick={() => !all && nav('/accounts/' + r.id)}>{all && <Table.Td>{r.company}</Table.Td>}<Table.Td>{r.code}</Table.Td><Table.Td>{r.name}</Table.Td>
        <Table.Td className="num">{Number(r.debit) ? money(r.debit, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(r.credit) ? money(r.credit, { symbol: false }) : ''}</Table.Td></Table.Tr>)}</Table.Tbody>
      <Table.Tfoot><Table.Tr>{all && <Table.Td />}<Table.Td /><Table.Td fw={700}>Totals {Number(d.total_debit).toFixed(2) === Number(d.total_credit).toFixed(2) && <Badge ml="sm" color="teal" variant="light">balanced</Badge>}</Table.Td>
        <Table.Td className="num" fw={700}>{money(d.total_debit, { symbol: false })}</Table.Td><Table.Td className="num" fw={700}>{money(d.total_credit, { symbol: false })}</Table.Td></Table.Tr></Table.Tfoot>
    </Table>)
  if (k.startsWith('ageing')) return (
    <Table verticalSpacing={3} fz="sm" highlightOnHover>
      <Table.Thead><Table.Tr><Table.Th>{d.party === 'customer' ? 'Customer' : 'Supplier'}</Table.Th>{all && <Table.Th>Co.</Table.Th>}<Table.Th className="num">0–30 days</Table.Th><Table.Th className="num">31–60</Table.Th><Table.Th className="num">61–90</Table.Th><Table.Th className="num">Over 90</Table.Th><Table.Th className="num">Brought forward</Table.Th><Table.Th className="num">Total</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>{d.rows.map((r: any, i: number) => <Table.Tr key={i}><Table.Td>{r.name}</Table.Td>{all && <Table.Td>{r.company}</Table.Td>}
        {['current', 'd30', 'd60', 'd90', 'brought_forward'].map(c => <Table.Td key={c} className="num" c={c === 'd90' && Number(r[c]) > 0 ? 'red' : undefined}>{Number(r[c]) ? money(r[c], { symbol: false }) : ''}</Table.Td>)}
        <Table.Td className="num" fw={600}>{money(r.balance, { symbol: false })}</Table.Td></Table.Tr>)}</Table.Tbody>
      <Table.Tfoot><Table.Tr><Table.Td fw={700}>Total</Table.Td>{all && <Table.Td />}{['current', 'd30', 'd60', 'd90', 'brought_forward', 'balance'].map(c => <Table.Td key={c} className="num" fw={700}>{money(d.totals[c], { symbol: false })}</Table.Td>)}</Table.Tr></Table.Tfoot>
    </Table>)
  const cost = k === 'sales-by-item' && d.some((r: any) => r.cost != null)          // counter sales don't get cost or profit
  if (k === 'sales-by-item') return (
    <Table verticalSpacing={3} fz="sm">
      <Table.Thead><Table.Tr><Table.Th>Item</Table.Th>{all && <Table.Th>Co.</Table.Th>}<Table.Th className="num">Qty sold</Table.Th><Table.Th className="num">Sales</Table.Th>{cost && <><Table.Th className="num">Cost</Table.Th><Table.Th className="num">Profit</Table.Th><Table.Th className="num">Margin</Table.Th></>}</Table.Tr></Table.Thead>
      <Table.Tbody>{d.map((r: any, i: number) => <Table.Tr key={i}><Table.Td><Text size="sm" fw={600}>{r.code}</Text><Text size="xs" c="dimmed">{r.description}</Text></Table.Td>{all && <Table.Td>{r.company}</Table.Td>}
        <Table.Td className="num">{qty(r.qty)} {r.base_uom}</Table.Td><Table.Td className="num">{money(r.sales, { symbol: false })}</Table.Td>{cost && <><Table.Td className="num">{money(r.cost, { symbol: false })}</Table.Td>
        <Table.Td className="num" fw={600}>{money(r.profit, { symbol: false })}</Table.Td><Table.Td className="num">{Number(r.sales) ? Math.round(Number(r.profit) / Number(r.sales) * 100) + '%' : ''}</Table.Td></>}</Table.Tr>)}</Table.Tbody>
    </Table>)
  if (k === 'sales-by-customer') return (
    <Table verticalSpacing={3} fz="sm"><Table.Thead><Table.Tr><Table.Th>Customer</Table.Th>{all && <Table.Th>Co.</Table.Th>}<Table.Th className="num">Documents</Table.Th><Table.Th className="num">Sales</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>{d.map((r: any, i: number) => <Table.Tr key={i}><Table.Td>{r.customer}</Table.Td>{all && <Table.Td>{r.company}</Table.Td>}<Table.Td className="num">{r.docs}</Table.Td><Table.Td className="num">{money(r.sales, { symbol: false })}</Table.Td></Table.Tr>)}</Table.Tbody></Table>)
  if (k.endsWith('-statement')) return (
    <>
      <Group justify="space-between" mb="sm"><div><Text fw={700} size="lg">{d.party?.code} · {d.party?.name}</Text><Text size="sm" c="dimmed">{fmtDate(d.from)} – {fmtDate(d.to)}</Text></div>
        <div style={{ textAlign: 'right' }}><Text size="sm" c="dimmed">{d.kind === 'customer' ? 'Owes us' : 'We owe'}</Text><Text fw={800} size="xl">{money(d.closing)}</Text></div></Group>
      <Table verticalSpacing={4} fz="sm" highlightOnHover>
        <Table.Thead><Table.Tr><Table.Th>Date</Table.Th><Table.Th>Document</Table.Th><Table.Th>Reference</Table.Th><Table.Th>Matched with</Table.Th>
          <Table.Th className="num">{d.kind === 'customer' ? 'Charged' : 'Billed'}</Table.Th><Table.Th className="num">Paid / credited</Table.Th><Table.Th className="num">Balance</Table.Th><Table.Th className="num">Invoice still owes</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          <Table.Tr><Table.Td colSpan={6} c="dimmed">Balance brought forward</Table.Td><Table.Td className="num" fw={600}>{money(d.opening, { symbol: false })}</Table.Td><Table.Td /></Table.Tr>
          {d.rows.map((r: any) => <Table.Tr key={r.id} className="clickable" onClick={() => nav('/doc/' + r.id)}>
            <Table.Td>{fmtDate(r.doc_date)}</Table.Td><Table.Td><Text size="sm" fw={600}>{r.doc_no}</Text><Text size="xs" c="dimmed">{r.label}</Text></Table.Td>
            <Table.Td c="dimmed">{r.reference && r.reference !== 'DEMO' ? r.reference : ''}</Table.Td><Table.Td><Text size="xs">{r.matched || ''}</Text></Table.Td>
            <Table.Td className="num">{Number(r.increase) ? money(r.increase, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(r.decrease) ? money(r.decrease, { symbol: false }) : ''}</Table.Td>
            <Table.Td className="num" fw={600}>{money(r.balance, { symbol: false })}</Table.Td>
            <Table.Td className="num">{r.outstanding != null ? (Number(r.outstanding) > 0 ? money(r.outstanding, { symbol: false }) : <Text span size="xs" c="teal">paid</Text>) : ''}</Table.Td></Table.Tr>)}
        </Table.Tbody>
        <Table.Tfoot><Table.Tr><Table.Td colSpan={6} fw={700}>Closing balance</Table.Td><Table.Td className="num" fw={800}>{money(d.closing, { symbol: false })}</Table.Td><Table.Td /></Table.Tr></Table.Tfoot>
      </Table>
    </>)
  if (k === 'pos-shifts') return (
    <Table verticalSpacing={4} fz="sm">
      <Table.Thead><Table.Tr><Table.Th>Shift</Table.Th><Table.Th>Cashier</Table.Th><Table.Th>Opened</Table.Th><Table.Th>Closed</Table.Th><Table.Th className="num">Sales</Table.Th>
        <Table.Th className="num">Cash</Table.Th><Table.Th className="num">Card</Table.Th><Table.Th className="num">E-wallet</Table.Th><Table.Th className="num">Expected cash</Table.Th><Table.Th className="num">Counted</Table.Th><Table.Th className="num">Over / short</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>{d.map((s: any) => <Table.Tr key={s.id}>
        <Table.Td fw={600}>{s.shift_no}</Table.Td><Table.Td>{s.cashier}</Table.Td><Table.Td>{new Date(s.opened_at).toLocaleString('en-GB')}</Table.Td>
        <Table.Td>{s.closed_at ? new Date(s.closed_at).toLocaleString('en-GB') : <Badge color="teal" variant="light">open</Badge>}</Table.Td>
        <Table.Td className="num">{s.sales}</Table.Td><Table.Td className="num">{money(s.by_method.cash.total, { symbol: false })}</Table.Td>
        <Table.Td className="num">{money(s.by_method.card.total, { symbol: false })}</Table.Td><Table.Td className="num">{money(s.by_method.ewallet.total, { symbol: false })}</Table.Td>
        <Table.Td className="num">{money(s.expected_cash, { symbol: false })}</Table.Td><Table.Td className="num">{s.closed_at ? money(s.counted_cash, { symbol: false }) : ''}</Table.Td>
        <Table.Td className="num">{s.closed_at ? <Text span size="sm" fw={600} c={Number(s.difference) === 0 ? 'teal' : 'red'}>{Number(s.difference) === 0 ? 'balanced' : money(s.difference, { symbol: false, sign: true })}</Text> : ''}
          {s.note && <Text size="xs" c="dimmed">{s.note}</Text>}</Table.Td></Table.Tr>)}</Table.Tbody>
    </Table>)
  if (k === 'stock-value') return (
    <>
      <Table verticalSpacing={3} fz="sm"><Table.Thead><Table.Tr>{all && <Table.Th>Co.</Table.Th>}<Table.Th>Item group</Table.Th><Table.Th className="num">Items</Table.Th><Table.Th className="num">Value</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{d.rows.map((r: any, i: number) => <Table.Tr key={i}>{all && <Table.Td>{r.company}</Table.Td>}<Table.Td>{r.item_group}</Table.Td><Table.Td className="num">{r.items}</Table.Td><Table.Td className="num">{money(r.value, { symbol: false })}</Table.Td></Table.Tr>)}</Table.Tbody>
        <Table.Tfoot><Table.Tr>{all && <Table.Td />}<Table.Td fw={700}>Total</Table.Td><Table.Td /><Table.Td className="num" fw={700}>{money(d.total)}</Table.Td></Table.Tr></Table.Tfoot></Table>
      <Alert mt="md" color={Number(d.total) === Number(d.ledger) ? 'teal' : 'orange'} variant="light">Stock account in the ledger: {money(d.ledger)}{Number(d.total) === Number(d.ledger) ? ', matches the item values exactly.' : '.'}</Alert>
    </>)
  return null
}
