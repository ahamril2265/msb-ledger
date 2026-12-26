import { useEffect, useMemo, useState } from 'react'
import { Alert, Badge, Button, Group, NumberInput, Paper, ScrollArea, Table, Tabs, Text, TextInput, Title } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { IconDeviceFloppy } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, fmtDate } from '../app-context'

const TYPE: Record<string, string> = { asset: 'Asset', liability: 'Liability', equity: 'Equity', income: 'Income', cogs: 'Cost of sales', expense: 'Expense' }
const DEBIT = ['asset', 'cogs', 'expense']
const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : ''
const n = (v: any) => Number(v || 0)

/** Beginning balances (Peachtree's "Chart of Accounts Beginning Balances"): what every account, customer, supplier and item
 *  held on the day before MSB Ledger took over. Anything that doesn't balance goes to Opening Balance Equity (suspense). */
export default function OpeningBalances() {
  const { money, companyId } = useApp()
  const [d, setD] = useState<any>(null); const [asAt, setAsAt] = useState<Date | null>(null); const [q, setQ] = useState('')
  const [acc, setAcc] = useState<Record<number, number>>({}); const [cus, setCus] = useState<Record<number, number>>({}); const [sup, setSup] = useState<Record<number, number>>({})
  const [stk, setStk] = useState<Record<number, { qty: number; unit_cost: number; value: number }>>({}); const [stockTouched, setStockTouched] = useState(false)
  const [busy, setBusy] = useState(false); const [dirty, setDirty] = useState(false)
  const load = () => api('/opening-balances').then(r => {
    setD(r); setAsAt(new Date(r.as_at)); setDirty(false); setStockTouched(false)
    setAcc(Object.fromEntries(r.accounts.map((a: any) => [a.id, n(a.amount)])))
    setCus(Object.fromEntries(r.customers.map((a: any) => [a.id, n(a.amount)]))); setSup(Object.fromEntries(r.suppliers.map((a: any) => [a.id, n(a.amount)])))
    setStk(Object.fromEntries(r.items.map((i: any) => [i.id, { qty: n(i.qty), unit_cost: n(i.unit_cost), value: n(i.value) }])))
  })
  useEffect(() => { if (companyId !== 'ALL') load() }, [companyId])
  const t = useMemo(() => {
    if (!d) return null
    const debitAcc = d.accounts.filter((a: any) => DEBIT.includes(a.type)).reduce((s: number, a: any) => s + n(acc[a.id]), 0)
    const creditAcc = d.accounts.filter((a: any) => !DEBIT.includes(a.type)).reduce((s: number, a: any) => s + n(acc[a.id]), 0)
    const debtors = Object.values(cus).reduce((s, v) => s + n(v), 0); const creditors = Object.values(sup).reduce((s, v) => s + n(v), 0)
    const stock = Object.values(stk).reduce((s, v) => s + n(v.value), 0)   // exact recorded value until an item is changed
    const income = d.accounts.filter((a: any) => a.type === 'income').reduce((s: number, a: any) => s + n(acc[a.id]), 0)
    const costs = d.accounts.filter((a: any) => a.type === 'cogs' || a.type === 'expense').reduce((s: number, a: any) => s + n(acc[a.id]), 0)
    const dr = debitAcc + debtors + stock, cr = creditAcc + creditors
    return { dr, cr, diff: Math.round((dr - cr) * 100) / 100, debtors, creditors, stock, net: income - costs }
  }, [d, acc, cus, sup, stk])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  if (!d || !t) return null
  const filt = (r: any) => !q || ((r.code || '') + ' ' + (r.name || r.description || '')).toLowerCase().includes(q.toLowerCase())
  const amount = (val: number, set: (v: number) => void, label: string) =>
    <NumberInput size="xs" hideControls thousandSeparator decimalScale={2} value={val || ''} placeholder="0.00" aria-label={label}
      onChange={v => { set(Number(v) || 0); setDirty(true) }} styles={{ input: { textAlign: 'right' } }} w={150} />
  const save = async () => {
    setBusy(true)
    try {
      const r = await api('/opening-balances', { method: 'PUT', body: {
        as_at: iso(asAt), accounts: d.accounts.map((a: any) => ({ id: a.id, amount: n(acc[a.id]) })),
        customers: d.customers.map((c: any) => ({ id: c.id, amount: n(cus[c.id]) })), suppliers: d.suppliers.map((c: any) => ({ id: c.id, amount: n(sup[c.id]) })),
        items: stockTouched ? d.items.map((i: any) => ({ id: i.id, qty: n(stk[i.id]?.qty), unit_cost: n(stk[i.id]?.unit_cost) })) : null } })
      ok(r.document || r.stock_document ? `Beginning balances saved (${[r.document, r.stock_document].filter(Boolean).join(', ')})` : 'Beginning balances cleared'); load()
    } finally { setBusy(false) }
  }
  const locked = d.locked_until && asAt && iso(asAt) <= d.locked_until
  return (
    <>
      <Group justify="space-between" align="flex-end" mb="xs">
        <div><Title order={2}>Beginning balances</Title>
          <Text c="dimmed" size="sm">What each account, customer, supplier and item held on the day before you started using MSB Ledger. Enter amounts as positive numbers in their usual column.</Text></div>
        <Group align="flex-end">
          <DateInput label="Balances as of" valueFormat="DD MMM YYYY" value={asAt} onChange={v => { setAsAt(v); setDirty(true) }} w={170} />
          <Button leftSection={<IconDeviceFloppy size={16} />} loading={busy} onClick={save} disabled={!dirty}>Save</Button>
        </Group>
      </Group>
      {d.posted && <Text size="xs" c="dimmed" mb="xs">Saved before as of {fmtDate(d.as_at)}. Saving again replaces them.</Text>}
      {locked && <Alert color="gray" variant="light" p="xs" mb="xs">The books are locked up to {fmtDate(d.locked_until)}. Beginning balances may still be dated then; ordinary postings stay blocked.</Alert>}

      <Paper withBorder radius="md" p="sm" mb="sm">
        <Group justify="space-between" wrap="wrap" gap="lg">
          <div><Text size="xs" c="dimmed">Assets, expenses (debits)</Text><Text fw={700}>{money(t.dr)}</Text></div>
          <div><Text size="xs" c="dimmed">Liabilities, equity, income (credits)</Text><Text fw={700}>{money(t.cr)}</Text></div>
          <div><Text size="xs" c="dimmed">Difference (posts to Opening Balance Equity)</Text>
            <Text fw={800} c={t.diff ? 'orange.7' : 'teal.7'}>{t.diff ? money(Math.abs(t.diff)) + (t.diff > 0 ? ' Cr' : ' Dr') : 'Balanced ✓'}</Text></div>
          <div><Text size="xs" c="dimmed">Net income (income − expenses)</Text><Text fw={700}>{money(t.net)}</Text></div>
        </Group>
        <Text size="xs" c="dimmed" mt={6}>Trade debtors {money(t.debtors)} come from the customers tab, trade creditors {money(t.creditors)} from the suppliers tab, and stock {money(t.stock)} from the stock tab, so each customer, supplier and item starts with its own balance.</Text>
      </Paper>

      <Group mb="xs"><TextInput placeholder="Filter by code or name" value={q} onChange={e => setQ(e.currentTarget.value)} w={280} /></Group>
      <Tabs defaultValue="accounts" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="accounts">Accounts</Tabs.Tab>
          <Tabs.Tab value="customers" rightSection={<Badge size="xs" variant="light">{money(t.debtors)}</Badge>}>Customers</Tabs.Tab>
          <Tabs.Tab value="suppliers" rightSection={<Badge size="xs" variant="light">{money(t.creditors)}</Badge>}>Suppliers</Tabs.Tab>
          <Tabs.Tab value="stock" rightSection={<Badge size="xs" variant="light">{money(t.stock)}</Badge>}>Stock</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="accounts" pt="sm">
          <Paper withBorder radius="md"><ScrollArea.Autosize mah="60vh"><Table stickyHeader verticalSpacing={3} fz="sm">
            <Table.Thead><Table.Tr><Table.Th>Account</Table.Th><Table.Th>Description</Table.Th><Table.Th>Type</Table.Th>
              <Table.Th className="num">Assets, expenses</Table.Th><Table.Th className="num">Liabilities, equity, income</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.accounts.filter(filt).map((a: any) => <Table.Tr key={a.id}>
              <Table.Td fw={600}>{a.code}</Table.Td><Table.Td>{a.name}</Table.Td><Table.Td c="dimmed">{TYPE[a.type]}</Table.Td>
              <Table.Td>{DEBIT.includes(a.type) && <Group justify="flex-end">{amount(acc[a.id], v => setAcc({ ...acc, [a.id]: v }), `${a.code} debit`)}</Group>}</Table.Td>
              <Table.Td>{!DEBIT.includes(a.type) && <Group justify="flex-end">{amount(acc[a.id], v => setAcc({ ...acc, [a.id]: v }), `${a.code} credit`)}</Group>}</Table.Td>
            </Table.Tr>)}
              <Table.Tr><Table.Td colSpan={3} c="dimmed">Trade debtors (customers tab) · stock (stock tab)</Table.Td><Table.Td className="num">{money(t.debtors + t.stock, { symbol: false })}</Table.Td><Table.Td /></Table.Tr>
              <Table.Tr><Table.Td colSpan={3} c="dimmed">Trade creditors (suppliers tab)</Table.Td><Table.Td /><Table.Td className="num">{money(t.creditors, { symbol: false })}</Table.Td></Table.Tr>
              <Table.Tr><Table.Td colSpan={3} fw={700}>Total</Table.Td><Table.Td className="num" fw={700}>{money(t.dr, { symbol: false })}</Table.Td><Table.Td className="num" fw={700}>{money(t.cr, { symbol: false })}</Table.Td></Table.Tr>
            </Table.Tbody></Table></ScrollArea.Autosize></Paper>
        </Tabs.Panel>
        {(['customers', 'suppliers'] as const).map(kind => {
          const rows = d[kind]; const val = kind === 'customers' ? cus : sup; const set = kind === 'customers' ? setCus : setSup
          return <Tabs.Panel key={kind} value={kind} pt="sm">
            <Text size="sm" c="dimmed" mb="xs">{kind === 'customers' ? 'How much each customer owed you. It shows as "brought forward" in ageing and on statements, and receipts can be matched against it.' : 'How much you owed each supplier.'}</Text>
            <Paper withBorder radius="md"><ScrollArea.Autosize mah="60vh"><Table stickyHeader verticalSpacing={3} fz="sm">
              <Table.Thead><Table.Tr><Table.Th>Code</Table.Th><Table.Th>Name</Table.Th><Table.Th className="num">{kind === 'customers' ? 'Owed to us' : 'We owe'}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>{rows.filter(filt).map((p: any) => <Table.Tr key={p.id}><Table.Td fw={600}>{p.code}</Table.Td><Table.Td>{p.name}</Table.Td>
                <Table.Td><Group justify="flex-end">{amount(val[p.id], v => set({ ...val, [p.id]: v }), `${p.code} opening`)}</Group></Table.Td></Table.Tr>)}
                {!rows.length && <Table.Tr><Table.Td colSpan={3}><Text c="dimmed" size="sm">No {kind} yet. Add them first, then enter what they owed.</Text></Table.Td></Table.Tr>}
              </Table.Tbody></Table></ScrollArea.Autosize></Paper>
          </Tabs.Panel>
        })}
        <Tabs.Panel value="stock" pt="sm">
          {d.stock_editable ? <Text size="sm" c="dimmed" mb="xs">Quantity on hand and what each unit cost. Their value becomes the opening stock, and the starting average cost. It all starts at your default stock location; move it to other places with a stock transfer afterwards.</Text>
            : <Alert color="gray" variant="light" p="xs" mb="xs">Opening stock is fixed now that items have been bought, sold, moved or adjusted (changing it would break the average costs). Correct stock with a stock adjustment instead.</Alert>}
          <Paper withBorder radius="md"><ScrollArea.Autosize mah="60vh"><Table stickyHeader verticalSpacing={3} fz="sm">
            <Table.Thead><Table.Tr><Table.Th>Item</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">Quantity</Table.Th><Table.Th>Unit</Table.Th><Table.Th className="num">Unit cost</Table.Th><Table.Th className="num">Value</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.items.filter(filt).map((i: any) => { const v = stk[i.id] || { qty: 0, unit_cost: 0, value: 0 }
              const put = (patch: any) => { const x = { ...v, ...patch }; x.value = Math.round(x.qty * x.unit_cost * 100) / 100; setStk({ ...stk, [i.id]: x }); setStockTouched(true); setDirty(true) }
              return <Table.Tr key={i.id}><Table.Td fw={600}>{i.code}</Table.Td><Table.Td>{i.description}</Table.Td>
                <Table.Td><Group justify="flex-end"><NumberInput size="xs" hideControls disabled={!d.stock_editable} min={0} decimalScale={4} thousandSeparator value={v.qty || ''} placeholder="0" w={110} aria-label={`${i.code} quantity`}
                  onChange={x => put({ qty: Number(x) || 0 })} styles={{ input: { textAlign: 'right' } }} /></Group></Table.Td>
                <Table.Td c="dimmed">{i.unit}</Table.Td>
                <Table.Td><Group justify="flex-end"><NumberInput size="xs" hideControls disabled={!d.stock_editable} min={0} decimalScale={6} value={v.unit_cost || ''} placeholder="0.00" w={110} aria-label={`${i.code} unit cost`}
                  onChange={x => put({ unit_cost: Number(x) || 0 })} styles={{ input: { textAlign: 'right' } }} /></Group></Table.Td>
                <Table.Td className="num">{money(v.value, { symbol: false })}</Table.Td></Table.Tr> })}
              {!d.items.length && <Table.Tr><Table.Td colSpan={6}><Text c="dimmed" size="sm">No stock items yet. Add your items first.</Text></Table.Td></Table.Tr>}
            </Table.Tbody></Table></ScrollArea.Autosize></Paper>
        </Tabs.Panel>
      </Tabs>
    </>
  )
}
