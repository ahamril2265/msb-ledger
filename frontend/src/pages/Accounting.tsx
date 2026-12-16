import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Alert, Badge, Button, Checkbox, Grid, Group, NumberInput, Paper, Table, Text, TextInput, Title, Stack, Select, Modal } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { IconLock, IconLockOpen, IconRefresh } from '@tabler/icons-react'
import { api, ok } from '../api'
import { codeFirstFilter } from '../components/Pickers'
import { useApp, DOC_NAMES, fmtDate, today } from '../app-context'

const TYPE_NAMES: Record<string, string> = { asset: 'Assets', liability: 'Liabilities', equity: 'Equity', income: 'Income', cogs: 'Cost of sales', expense: 'Expenses' }
const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : null

export function Accounts() {
  const nav = useNavigate(); const { money, companyId } = useApp(); const [rows, setRows] = useState<any[]>([]); const [q, setQ] = useState('')
  useEffect(() => { if (companyId !== 'ALL') api('/accounts').then(setRows) }, [companyId])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  const shown = rows.filter(r => !q || (r.code + r.name).toLowerCase().includes(q.toLowerCase()))
  return (
    <>
      <Title order={2} mb={4}>Chart of accounts</Title>
      <Text c="dimmed" mb="md">Each customer and supplier also has its own account under Trade Debtors / Trade Creditors, as in SQL Account.</Text>
      <TextInput placeholder="Filter accounts" value={q} onChange={e => setQ(e.currentTarget.value)} w={300} mb="sm" />
      {Object.keys(TYPE_NAMES).map(t => {
        const list = shown.filter(r => r.type === t); if (!list.length) return null
        const sign = ['asset', 'cogs', 'expense'].includes(t) ? 1 : -1
        return (
          <Paper key={t} withBorder radius="md" p="md" mb="md">
            <Group justify="space-between" mb="xs"><Text fw={700}>{TYPE_NAMES[t]}</Text><Text fw={700}>{money(sign * list.reduce((s, r) => s + Number(r.balance), 0))}</Text></Group>
            <Table highlightOnHover verticalSpacing={4} fz="sm"><Table.Tbody>
              {list.map(r => <Table.Tr key={r.id} className="clickable" onClick={() => nav('/accounts/' + r.id)}>
                <Table.Td w={140} fw={600}>{r.code}</Table.Td><Table.Td>{r.name} {r.special && <Badge size="xs" variant="light" ml={6}>{r.special.replace('_', ' ').toLowerCase()}</Badge>}</Table.Td>
                <Table.Td className="num">{money(sign * Number(r.balance))}</Table.Td></Table.Tr>)}
            </Table.Tbody></Table>
          </Paper>)
      })}
    </>
  )
}

export function Ledger() {
  const { id } = useParams(); const nav = useNavigate(); const { money } = useApp(); const [rows, setRows] = useState<any[]>([]); const [acc, setAcc] = useState<any>(null)
  useEffect(() => { api(`/accounts/${id}/ledger`).then(setRows); api('/accounts').then((a: any[]) => setAcc(a.find(x => String(x.id) === id))) }, [id])
  return (
    <>
      <Title order={2} mb="md">{acc ? `${acc.code} · ${acc.name}` : 'Ledger'}</Title>
      <Paper withBorder radius="md" p="md">
        <Table highlightOnHover verticalSpacing={4} fz="sm">
          <Table.Thead><Table.Tr><Table.Th>Date</Table.Th><Table.Th>Document</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">Debit</Table.Th><Table.Th className="num">Credit</Table.Th><Table.Th className="num">Balance</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{rows.map(r => <Table.Tr key={r.id} className="clickable" onClick={() => nav('/doc/' + r.document_id)}>
            <Table.Td>{fmtDate(r.entry_date)}</Table.Td><Table.Td>{DOC_NAMES[r.doc_type]} {r.doc_no}</Table.Td><Table.Td c="dimmed">{r.description}</Table.Td>
            <Table.Td className="num">{Number(r.debit) ? money(r.debit, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(r.credit) ? money(r.credit, { symbol: false }) : ''}</Table.Td>
            <Table.Td className="num" fw={600}>{money(r.running, { symbol: false })}</Table.Td></Table.Tr>)}</Table.Tbody>
        </Table>
      </Paper>
    </>
  )
}

export function BankRec() {
  const { money, companyId } = useApp()
  const [accs, setAccs] = useState<any[]>([]); const [acc, setAcc] = useState<string | null>(null); const [rows, setRows] = useState<any[]>([])
  const [statement, setStatement] = useState<number>(0); const [sel, setSel] = useState<Set<number>>(new Set()); const [showCleared, setShowCleared] = useState(false)
  useEffect(() => { if (companyId !== 'ALL') api('/accounts').then((a: any[]) => { const b = a.filter(x => x.special === 'BANK' || x.special === 'CASH'); setAccs(b); setAcc(b[0] ? String(b[0].id) : null) }) }, [companyId])
  const load = () => acc && api(`/accounts/${acc}/ledger`).then(r => { setRows(r); setSel(new Set()) })
  useEffect(() => { load() }, [acc])
  const book = rows.reduce((s, r) => s + Number(r.debit) - Number(r.credit), 0)
  const cleared = rows.filter(r => r.cleared_on || sel.has(r.id)).reduce((s, r) => s + Number(r.debit) - Number(r.credit), 0)
  const clear = async (on: boolean) => { await api('/bank/clear', { body: { entry_ids: [...sel], cleared_on: on ? today() : null } }); ok(on ? 'Marked as cleared' : 'Un-cleared'); load() }
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  const shown = rows.filter(r => showCleared || !r.cleared_on)
  return (
    <>
      <Title order={2} mb={4}>Bank reconciliation</Title>
      <Text c="dimmed" mb="md">Tick the entries that appear on your bank statement. When the cleared balance equals the statement balance, the bank is reconciled.</Text>
      <Grid mb="md">
        <Grid.Col span={{ base: 12, md: 4 }}><Select label="Account" searchable selectFirstOptionOnChange filter={codeFirstFilter} nothingFoundMessage="No match" data={accs.map(a => ({ value: String(a.id), label: `${a.code} · ${a.name}` }))} value={acc} onChange={setAcc} /></Grid.Col>
        <Grid.Col span={{ base: 6, md: 2 }}><NumberInput label="Statement balance" decimalScale={2} thousandSeparator value={statement} onChange={v => setStatement(Number(v) || 0)} /></Grid.Col>
        <Grid.Col span={{ base: 6, md: 2 }}><Text size="sm" c="dimmed">Book balance</Text><Text fw={700} size="lg">{money(book)}</Text></Grid.Col>
        <Grid.Col span={{ base: 6, md: 2 }}><Text size="sm" c="dimmed">Cleared balance</Text><Text fw={700} size="lg">{money(cleared)}</Text></Grid.Col>
        <Grid.Col span={{ base: 6, md: 2 }}><Text size="sm" c="dimmed">Difference</Text><Text fw={700} size="lg" c={Math.abs(statement - cleared) < 0.005 ? 'teal' : 'orange'}>{money(statement - cleared)}</Text></Grid.Col>
      </Grid>
      <Paper withBorder radius="md" p="md">
        <Group mb="sm"><Button size="xs" disabled={!sel.size} onClick={() => clear(true)}>Mark {sel.size || ''} as cleared</Button>
          <Button size="xs" variant="default" disabled={!sel.size} onClick={() => clear(false)}>Un-clear</Button>
          <Checkbox label="Show cleared entries" checked={showCleared} onChange={e => setShowCleared(e.currentTarget.checked)} /></Group>
        <Table verticalSpacing={4} fz="sm">
          <Table.Thead><Table.Tr><Table.Th w={36} /><Table.Th>Date</Table.Th><Table.Th>Document</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">In</Table.Th><Table.Th className="num">Out</Table.Th><Table.Th>Cleared</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{shown.map(r => <Table.Tr key={r.id}>
            <Table.Td><Checkbox checked={sel.has(r.id)} onChange={e => { const s = new Set(sel); e.currentTarget.checked ? s.add(r.id) : s.delete(r.id); setSel(s) }} aria-label="Select" /></Table.Td>
            <Table.Td>{fmtDate(r.entry_date)}</Table.Td><Table.Td>{r.doc_no}</Table.Td><Table.Td c="dimmed">{r.description}</Table.Td>
            <Table.Td className="num">{Number(r.debit) ? money(r.debit, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(r.credit) ? money(r.credit, { symbol: false }) : ''}</Table.Td>
            <Table.Td>{r.cleared_on ? <Badge color="teal" variant="light">{fmtDate(r.cleared_on)}</Badge> : ''}</Table.Td></Table.Tr>)}</Table.Tbody>
        </Table>
      </Paper>
    </>
  )
}

export function Settings() {
  const { company, companyId, reload, me } = useApp()
  const [lock, setLock] = useState<string | null>(company?.locked_until ?? null); const [sym, setSym] = useState(company?.currency_symbol ?? '')
  const [busy, setBusy] = useState(''); const [log, setLog] = useState<any>(null)
  useEffect(() => { setLock(company?.locked_until ?? null); setSym(company?.currency_symbol ?? '') }, [company?.id])
  if (companyId === 'ALL' || !company) return <Alert>Choose one company at the top first.</Alert>
  const saveLock = async (v: string | null) => { await api('/company/lock', { method: 'PUT', body: { locked_until: v } }); ok(v ? `Locked up to ${fmtDate(v)}` : 'Period unlocked'); reload() }
  const reimport = async () => { setBusy('import'); try { setLog(await api(`/admin/reimport/${company.code}`, { method: 'POST' })); ok('Re-import finished'); reload() } finally { setBusy('') } }
  return (
    <>
      <Title order={2} mb="md">Settings · {company.name}</Title>
      <Grid>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <Paper withBorder radius="md" p="md" h="100%">
            <Group mb="xs">{company.locked_until ? <IconLock /> : <IconLockOpen />}<Text fw={700}>Period close & lock</Text></Group>
            <Text size="sm" c="dimmed" mb="sm">Nothing dated on or before this date can be posted, edited or cancelled. Use it after finishing a month or year.</Text>
            <Group align="flex-end"><DateInput label="Locked up to" valueFormat="DD MMM YYYY" clearable value={lock ? new Date(lock) : null} onChange={d => setLock(iso(d))} w={200} />
              <Button onClick={() => saveLock(lock)}>Save</Button>{company.locked_until && <Button variant="default" onClick={() => { setLock(null); saveLock(null) }}>Unlock</Button>}</Group>
          </Paper>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <Paper withBorder radius="md" p="md" h="100%">
            <Text fw={700} mb="xs">Currency</Text>
            <Text size="sm" c="dimmed" mb="sm">Symbol shown in front of amounts for this company (for example B$, RM or BND).</Text>
            <Group align="flex-end"><TextInput label="Symbol" value={sym} onChange={e => setSym(e.currentTarget.value)} w={120} />
              <Button onClick={async () => { await api('/company/settings', { method: 'PUT', body: { currency_symbol: sym } }); ok('Saved'); reload() }}>Save</Button></Group>
          </Paper>
        </Grid.Col>
        <Grid.Col span={12}>
          <Paper withBorder radius="md" p="md">
            <Text fw={700} mb="xs">Data from the old system</Text>
            <Text size="sm">Source: <b>{company.source_system}</b> · last imported {company.imported_at ? new Date(company.imported_at).toLocaleString() : 'never'}</Text>
            <Text size="sm" c="dimmed" mt={4} mb="sm">Re-import refreshes customers, suppliers, items, accounts and opening balances from {company.source_system}. Documents entered in MSB Ledger are kept.</Text>
            {me!.user.role === 'admin' ? <Button leftSection={<IconRefresh size={16} />} loading={busy === 'import'} onClick={reimport}>Re-import from {company.source_system}</Button> : <Text size="sm" c="dimmed">Only the owner can re-import.</Text>}
            {log && <Alert mt="sm" color="teal">Updated {log.accounts} accounts, {log.customers} customers, {log.suppliers} suppliers, {log.items} items.
              {Number(log.opening_suspense) !== 0 && ` The old system's books were out by ${log.opening_suspense}; that amount sits in Opening Balance Suspense.`}</Alert>}
          </Paper>
        </Grid.Col>
      </Grid>
    </>
  )
}
