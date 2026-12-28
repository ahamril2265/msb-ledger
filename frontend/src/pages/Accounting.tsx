import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ActionIcon, Alert, Badge, Button, Checkbox, FileInput, Grid, Group, NumberInput, Paper, Switch, Table, Text, TextInput, Title, Stack, Select, Modal, Tabs } from '@mantine/core'
import { notifications } from '@mantine/notifications'
const notifyErr = (message: string) => notifications.show({ color: 'red', title: 'Not done', message })
import { DateInput } from '@mantine/dates'
import { IconBuilding, IconShieldLock, IconTemplate, IconBuildingPlus, IconChevronRight, IconDatabaseExport, IconDatabaseImport, IconLock, IconLockOpen, IconPlus, IconRefresh, IconTrash } from '@tabler/icons-react'
import { api, ok, session, download as saveFile } from '../api'
import { codeFirstFilter } from '../components/Pickers'
import SecurityPanel from '../components/SecurityPanel'
import TemplatesPanel from '../print/TemplatesPanel'
import { useApp, DOC_NAMES, fmtDate, today } from '../app-context'

const TYPE_NAMES: Record<string, string> = { asset: 'Assets', liability: 'Liabilities', equity: 'Equity', income: 'Income', cogs: 'Cost of sales', expense: 'Expenses' }
const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : null

const TYPE_OPTIONS = Object.entries(TYPE_NAMES).map(([value, label]) => ({ value, label }))
const blankAccount = { id: 0, code: '', name: '', type: 'expense', bank_or_cash: '', active: true }

export function Accounts() {
  const nav = useNavigate(); const { money, companyId, can, tick } = useApp()
  const [rows, setRows] = useState<any[]>([]); const [q, setQ] = useState(''); const [showOff, setShowOff] = useState(false)
  const [edit, setEdit] = useState<any>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState('')
  const manage = can('accounting')
  const load = () => api(manage ? '/accounts?all=1&parties=1' : '/accounts').then(setRows)
  const [openSubs, setOpenSubs] = useState<Record<string, boolean>>({})
  useEffect(() => { if (companyId !== 'ALL') load() }, [companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  // customer and supplier accounts sit under their control account; the control account shows their total
  const subs = (special: string) => rows.filter(r => r.special === special)
  const subOf: Record<string, string> = { AR_CONTROL: 'CUSTOMER', AP_CONTROL: 'SUPPLIER' }
  const shown = rows.filter(r => !['CUSTOMER', 'SUPPLIER'].includes(r.special) && (showOff || r.active !== false) && (!q || (r.code + r.name).toLowerCase().includes(q.toLowerCase())
    || (subOf[r.special] && subs(subOf[r.special]).some(x => (x.code + x.name).toLowerCase().includes(q.toLowerCase())))))
  const bal = (r: any) => Number(r.balance || 0) + (subOf[r.special] ? subs(subOf[r.special]).reduce((t, x) => t + Number(x.balance || 0), 0) : 0)
  const open = (r?: any) => {
    setErr('')
    setEdit(r ? { ...r, bank_or_cash: r.special === 'BANK' ? 'bank' : r.special === 'CASH' ? 'cash' : '' } : { ...blankAccount })
  }
  const save = async () => {
    setBusy(true); setErr('')
    const body = { code: edit.code, name: edit.name, type: edit.type, bank_or_cash: edit.bank_or_cash || null, active: edit.active }
    try {
      if (edit.id) await api(`/accounts/${edit.id}`, { method: 'PUT', body, quiet: true }); else await api('/accounts', { body, quiet: true })
      ok(edit.id ? 'Account saved' : `Account ${edit.code.toUpperCase()} created`); setEdit(null); load()
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const del = async () => {
    if (!window.confirm(`Delete account ${edit.code} ${edit.name}? This can't be undone.`)) return
    setBusy(true); setErr('')
    try { await api(`/accounts/${edit.id}`, { method: 'DELETE', quiet: true }); ok('Account deleted'); setEdit(null); load() } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const locked = edit && edit.id && (edit.system || (edit.used || []).some((u: string) => u.includes('ledger entries')))
  const isBankSpecial = (r: any) => r.special === 'BANK' || r.special === 'CASH'
  return (
    <>
      <Group justify="space-between" align="flex-end" mb="md">
        <div><Title order={2} mb={4}>Chart of accounts</Title>
          <Text c="dimmed" size="sm">Each customer and supplier also has its own account under Trade Debtors / Trade Creditors, as in SQL Account.{manage ? ' Click an account to edit it; the arrow opens its ledger.' : ''}</Text></div>
        {manage && <Button leftSection={<IconPlus size={16} />} onClick={() => open()}>New account</Button>}
      </Group>
      <Group mb="sm" gap="lg">
        <TextInput placeholder="Filter accounts" value={q} onChange={e => setQ(e.currentTarget.value)} w={300} />
        {manage && <Switch label="Show switched-off accounts" checked={showOff} onChange={e => setShowOff(e.currentTarget.checked)} />}
      </Group>
      {Object.keys(TYPE_NAMES).map(t => {
        const list = shown.filter(r => r.type === t); if (!list.length) return null
        const sign = ['asset', 'cogs', 'expense'].includes(t) ? 1 : -1
        return (
          <Paper key={t} withBorder radius="md" p="md" mb="md">
            <Group justify="space-between" mb="xs"><Text fw={700}>{TYPE_NAMES[t]}</Text>{manage && <Text fw={700}>{money(sign * list.reduce((s, r) => s + bal(r), 0))}</Text>}</Group>
            <Table highlightOnHover verticalSpacing={4} fz="sm"><Table.Tbody>
              {list.flatMap(r => [<Table.Tr key={r.id} className="clickable" style={{ opacity: r.active === false ? 0.5 : 1 }} onClick={() => manage ? open(r) : nav('/accounts/' + r.id)}>
                <Table.Td w={140} fw={600}>{r.code}</Table.Td>
                <Table.Td>{r.name}
                  {r.system && <Badge size="xs" variant="light" ml={6}>{r.special.replace('_', ' ').toLowerCase()}</Badge>}
                  {!r.system && isBankSpecial(r) && <Badge size="xs" variant="light" color="teal" ml={6}>{r.special.toLowerCase()}</Badge>}
                  {r.active === false && <Badge size="xs" variant="light" color="gray" ml={6}>switched off</Badge>}</Table.Td>
                {manage && <Table.Td className="num">{money(sign * bal(r))}</Table.Td>}
                {manage && <Table.Td w={40}><ActionIcon variant="subtle" aria-label={`Open ledger for ${r.code}`} onClick={e => { e.stopPropagation(); nav('/accounts/' + r.id) }}><IconChevronRight size={16} /></ActionIcon></Table.Td>}
              </Table.Tr>,
              ...(manage && subOf[r.special] ? [<Table.Tr key={r.id + '-subs'}><Table.Td /><Table.Td colSpan={3}>
                <Text size="xs" c="blue" style={{ cursor: 'pointer' }} onClick={() => setOpenSubs({ ...openSubs, [r.special]: !openSubs[r.special] })}>
                  {openSubs[r.special] || q ? 'Hide' : 'Show'} {subs(subOf[r.special]).length} {r.special === 'AR_CONTROL' ? 'customer' : 'supplier'} accounts ({r.special === 'AR_CONTROL' ? 'each customer\'s invoices and receipts post to its own account' : 'each supplier\'s purchases and payments post to its own account'})</Text></Table.Td></Table.Tr>,
                ...((openSubs[r.special] || q) ? subs(subOf[r.special]).filter(x => !q || (x.code + x.name).toLowerCase().includes(q.toLowerCase())).map(x =>
                  <Table.Tr key={x.id} className="clickable" onClick={() => nav('/accounts/' + x.id)}>
                    <Table.Td pl={28} c="dimmed">{x.code}</Table.Td><Table.Td pl={28}>{x.name} <Badge size="xs" variant="light" color="gray" ml={6}>{x.party}</Badge></Table.Td>
                    <Table.Td className="num" c="dimmed">{money(sign * Number(x.balance))}</Table.Td>
                    <Table.Td><ActionIcon variant="subtle" aria-label={`Open ${x.party}`} onClick={e => { e.stopPropagation(); nav(x.party === 'customer' ? `/customers/${x.party_id}` : '/suppliers') }}><IconChevronRight size={16} /></ActionIcon></Table.Td></Table.Tr>) : [])] : [])])}
            </Table.Tbody></Table>
          </Paper>)
      })}

      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? `Account ${edit.code}` : 'New account'}>
        {edit && <Stack>
          {edit.system && <Alert color="blue" variant="light" p="xs">The posting rules use this account ({edit.special.replace('_', ' ').toLowerCase()}). You can rename it, but not change its type, switch it off or delete it.</Alert>}
          <Group grow>
            <TextInput label="Code" required value={edit.code} onChange={e => setEdit({ ...edit, code: e.currentTarget.value })} data-autofocus={!edit.id} />
            <Select label="Type" data={TYPE_OPTIONS} value={edit.type} allowDeselect={false} disabled={!!locked}
              onChange={v => setEdit({ ...edit, type: v, bank_or_cash: v === 'asset' ? edit.bank_or_cash : '' })}
              description={locked && !edit.system ? 'Has ledger entries: type is fixed' : undefined} />
          </Group>
          <TextInput label="Name" required value={edit.name} onChange={e => setEdit({ ...edit, name: e.currentTarget.value })} data-autofocus={!!edit.id} />
          {edit.type === 'asset' && !(edit.system && !isBankSpecial(edit)) && <Select label="Bank or cash account?" disabled={edit.system}
            data={[{ value: '', label: 'No' }, { value: 'bank', label: 'Bank account (receipts, payments, transfers)' }, { value: 'cash', label: 'Cash account (cash sales, petty cash)' }]}
            value={edit.bank_or_cash || ''} allowDeselect={false} onChange={v => setEdit({ ...edit, bank_or_cash: v || '' })} />}
          {!!edit.id && !edit.system && <Switch label="Account in use" checked={edit.active} onChange={e => setEdit({ ...edit, active: e.currentTarget.checked })}
            description="Switch off an account you no longer use: it disappears from the pickers and keeps its history. Its balance must be zero." />}
          {!!edit.id && <Text size="xs" c="dimmed">Balance {money(Number(edit.balance))}{edit.used?.length ? ` · used in ${edit.used.join(', ')}` : ' · never used'}</Text>}
          {err && <Alert color="red" variant="light" p="xs">{err}</Alert>}
          <Group justify="space-between">
            {!!edit.id && !edit.system && !edit.used?.length ? <Button variant="subtle" color="red" leftSection={<IconTrash size={16} />} onClick={del} loading={busy}>Delete</Button> : <span />}
            <Group><Button variant="default" onClick={() => setEdit(null)}>Cancel</Button>
              {!!edit.id && <Button variant="light" onClick={() => nav('/accounts/' + edit.id)}>Ledger</Button>}
              <Button onClick={save} loading={busy}>{edit.id ? 'Save' : 'Create account'}</Button></Group>
          </Group>
        </Stack>}
      </Modal>
    </>
  )
}

export function Ledger() {
  const { id } = useParams(); const nav = useNavigate(); const { money, tick } = useApp(); const [rows, setRows] = useState<any[]>([]); const [acc, setAcc] = useState<any>(null)
  useEffect(() => { api(`/accounts/${id}/ledger`).then(setRows); api('/accounts?all=1').then((a: any[]) => setAcc(a.find(x => String(x.id) === id))) }, [id, tick])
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

/** Owner only: download everything of theirs as one file, restore from such a file, or delete it all and start again. */
function BackupReset() {
  const [busy, setBusy] = useState(''); const [file, setFile] = useState<any>(null); const [fileErr, setFileErr] = useState('')
  const [resetOpen, setResetOpen] = useState(false); const [typed, setTyped] = useState(''); const [renamed, setRenamed] = useState<Record<string, string> | null>(null)
  const download = async () => {
    setBusy('backup')
    try {
      await saveFile('/admin/backup', 'msb-ledger-backup.json')
      ok('Backup downloaded')
    } catch (e: any) { notifyErr(e.message) } finally { setBusy('') }
  }
  const pick = async (f: File | null) => {
    setFileErr(''); setFile(null); if (!f) return
    try {
      const d = JSON.parse(await f.text())
      if (d.format !== 'msb-ledger-backup') throw new Error()
      setFile({ name: f.name, data: d })
    } catch { setFileErr('This is not an MSB Ledger backup file.') }
  }
  const restore = async () => {
    setBusy('restore')
    try {
      const r = await api<{ renamed: Record<string, string> }>('/admin/restore', { body: file.data })
      if (Object.keys(r.renamed).length) { setFile(null); setRenamed(r.renamed) } else window.location.href = '/admin/login?restored=1'
    } finally { setBusy('') }
  }
  const reset = async () => {
    setBusy('reset')
    try { await api('/admin/reset', { body: { confirm: typed } }); window.location.href = '/admin' } finally { setBusy('') }
  }
  const sm = file?.data.summary
  return (
    <Paper withBorder radius="md" p="md">
      <Text fw={700} mb={4}>Backup & reset</Text>
      <Text size="sm" c="dimmed" mb="md">A backup is one file with everything of yours: your companies, their documents and settings, and your staff's logins. Keep it somewhere safe; it contains your business data.</Text>
      <Grid>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack gap="xs" h="100%"><Text fw={600} size="sm">Download a backup</Text>
            <Text size="sm" c="dimmed">Take one before a big change, at month-end, and before a reset.</Text>
            <Button mt="auto" leftSection={<IconDatabaseExport size={16} />} loading={busy === 'backup'} onClick={download}>Download backup</Button></Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack gap="xs" h="100%"><Text fw={600} size="sm">Restore from a backup</Text>
            <Text size="sm" c="dimmed">Replaces everything of yours with the backup. You and your staff sign in again afterwards.</Text>
            <FileInput mt="auto" placeholder="Choose backup file (.json)" accept="application/json,.json" leftSection={<IconDatabaseImport size={16} />} onChange={pick} error={fileErr || undefined} clearable /></Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack gap="xs" h="100%"><Text fw={600} size="sm">Start again</Text>
            <Text size="sm" c="dimmed">Deletes your companies and logins, yours included. Companies with another owner stay.</Text>
            <Button mt="auto" color="red" variant="light" leftSection={<IconTrash size={16} />} onClick={() => { setTyped(''); setResetOpen(true) }}>Reset everything…</Button></Stack>
        </Grid.Col>
      </Grid>

      <Modal opened={!!file} onClose={() => setFile(null)} title="Restore this backup?">
        {sm && <Stack>
          <Table withRowBorders={false} verticalSpacing={2}><Table.Tbody>
            <Table.Tr><Table.Td c="dimmed">File</Table.Td><Table.Td>{file.name}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td c="dimmed">Made</Table.Td><Table.Td>{new Date(file.data.created_at).toLocaleString()}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td c="dimmed">Companies</Table.Td><Table.Td>{sm.companies.join(', ') || 'none'}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td c="dimmed">Documents</Table.Td><Table.Td>{sm.documents}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td c="dimmed">Logins</Table.Td><Table.Td>{sm.logins}</Table.Td></Table.Tr>
          </Table.Tbody></Table>
          <Alert color="orange">All your companies and logins are replaced by this backup. Anything entered since it was made is lost. Download a backup of the current data first if you may need it.</Alert>
          <Group justify="space-between"><Button variant="subtle" onClick={download} loading={busy === 'backup'}>Back up current data first</Button>
            <Group><Button variant="default" onClick={() => setFile(null)}>Cancel</Button><Button color="orange" loading={busy === 'restore'} onClick={restore}>Restore</Button></Group></Group>
        </Stack>}
      </Modal>

      <Modal opened={!!renamed} onClose={() => {}} withCloseButton={false} closeOnClickOutside={false} closeOnEscape={false} title="Backup restored">
        <Stack>
          <Text size="sm">Some usernames in the backup are already used by another company here, so they have changed. The passwords are the same as in the backup. Write these down:</Text>
          <Table withRowBorders={false} verticalSpacing={2}><Table.Tbody>{Object.entries(renamed ?? {}).map(([was, now]) => <Table.Tr key={was}><Table.Td>{was}</Table.Td><Table.Td>is now <b>{now}</b></Table.Td></Table.Tr>)}</Table.Tbody></Table>
          <Group justify="flex-end"><Button onClick={() => { window.location.href = '/admin/login?restored=1' }}>I've noted them, go to sign-in</Button></Group>
        </Stack>
      </Modal>

      <Modal opened={resetOpen} onClose={() => setResetOpen(false)} title="Reset everything?">
        <Stack>
          <Alert color="red">This deletes <b>all your companies, documents, stock, settings and logins</b>, including your own login. It cannot be undone except by restoring a backup. Companies with another owner are not touched.</Alert>
          <Button variant="light" leftSection={<IconDatabaseExport size={16} />} loading={busy === 'backup'} onClick={download}>Download a backup first</Button>
          <TextInput label="Type RESET to confirm" value={typed} onChange={e => setTyped(e.currentTarget.value)} autoComplete="off" />
          <Group justify="flex-end"><Button variant="default" onClick={() => setResetOpen(false)}>Cancel</Button>
            <Button color="red" disabled={typed !== 'RESET'} loading={busy === 'reset'} onClick={reset}>Delete everything</Button></Group>
        </Stack>
      </Modal>
    </Paper>
  )
}

/** Owner only: delete the open company and all its data (other companies and logins stay). */
function DeleteCompany() {
  const { company, me } = useApp()
  const [open, setOpen] = useState(false); const [typed, setTyped] = useState(''); const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try {
      const r = await api<{ deleted: string }>('/company/delete', { body: { confirm_name: typed } })
      ok(`${r.deleted} deleted`); session.setCompany(''); window.location.href = '/admin/'
    } finally { setBusy(false) }
  }
  const others = me!.companies.length - 1
  return (
    <Paper withBorder radius="md" p="md" style={{ borderColor: 'var(--mantine-color-red-light-color)' }}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div><Text fw={700}>Delete this company</Text>
          <Text size="sm" c="dimmed">Removes {company!.name} with all its documents, customers, suppliers, items, stock and accounts. {others > 0 ? `Your other ${others === 1 ? 'company stays' : `${others} companies stay`}, and so do the logins.` : 'It is your only company: you will be taken to New Company Setup. Your login and your staff\'s logins stay.'}</Text></div>
        <Button color="red" variant="light" leftSection={<IconTrash size={16} />} onClick={() => { setTyped(''); setOpen(true) }}>Delete…</Button>
      </Group>
      <Modal opened={open} onClose={() => setOpen(false)} title={`Delete ${company!.name}?`}>
        <Stack>
          <Alert color="red">All of {company!.name}'s data is deleted for good. It can only be brought back by restoring a backup made before now.</Alert>
          <Text size="sm">Take a backup first (Backup & reset, below) if you might need it.</Text>
          <TextInput label={`Type the company name to confirm: ${company!.name}`} value={typed} onChange={e => setTyped(e.currentTarget.value)} autoComplete="off" />
          <Group justify="flex-end"><Button variant="default" onClick={() => setOpen(false)}>Cancel</Button>
            <Button color="red" loading={busy} disabled={typed.trim().toLowerCase() !== company!.name.trim().toLowerCase()} onClick={go}>Delete company</Button></Group>
        </Stack>
      </Modal>
    </Paper>
  )
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/** Company details and defaults from the New Company Setup wizard; the owner can change them here. */
function CompanyProfile() {
  const { company, me, reload } = useApp(); const owner = me!.user.role === 'admin'
  const [p, setP] = useState<any>(null); const [edit, setEdit] = useState(false); const [types, setTypes] = useState<string[]>([])
  useEffect(() => { api('/company/profile').then(setP); setEdit(false) }, [company?.id])
  useEffect(() => { if (owner) api('/setup/options').then(o => setTypes(o.business_types)) }, [])
  if (!p) return null
  const T = (k: string, label: string, span = 6) => <Grid.Col span={{ base: 12, sm: span }}><TextInput label={label} value={p[k] ?? ''} readOnly={!edit} onChange={e => setP({ ...p, [k]: e.currentTarget.value })} /></Grid.Col>
  const save = async () => { await api('/company/profile', { method: 'PUT', body: p }); ok('Company details saved'); setEdit(false); reload() }
  return (
    <Paper withBorder radius="md" p="md">
      <Group justify="space-between" mb="xs"><Text fw={700}>Company information & defaults</Text>
        {owner && (edit ? <Group gap="xs"><Button variant="default" onClick={() => { api('/company/profile').then(setP); setEdit(false) }}>Cancel</Button><Button onClick={save}>Save</Button></Group>
          : <Button variant="light" onClick={() => setEdit(true)}>Edit</Button>)}</Group>
      <Grid>
        {T('name', 'Company name', 8)}
        <Grid.Col span={{ base: 12, sm: 4 }}>{edit ? <Select label="Business type" data={types} value={p.business_type} onChange={v => setP({ ...p, business_type: v })} allowDeselect={false} />
          : <TextInput label="Business type" value={p.business_type} readOnly />}</Grid.Col>
        {T('reg_no', 'Registration no.', 4)}{T('tax_no', 'Tax reference no.', 4)}{T('phone', 'Telephone', 4)}
        {T('address1', 'Address line 1')}{T('address2', 'Address line 2')}
        {T('city', 'City / town', 3)}{T('district', 'District', 3)}{T('postcode', 'Postcode', 3)}{T('country', 'Country', 3)}
        {T('email', 'Email')}{T('website', 'Website')}
      </Grid>
      <Grid mt="sm">
        <Grid.Col span={{ base: 12, sm: 4 }}><Select label="Posting method" readOnly={!edit} allowDeselect={false} value={p.posting_method} onChange={v => setP({ ...p, posting_method: v })}
          data={[{ value: 'real_time', label: 'Real time (post on save)' }, { value: 'batch', label: 'Batch (drafts, review, then post)' }]} /></Grid.Col>
        <Grid.Col span={{ base: 6, sm: 4 }}><Select label="Financial year starts" readOnly={!edit} allowDeselect={false} value={String(p.fiscal_year_start)} onChange={v => setP({ ...p, fiscal_year_start: Number(v) })}
          data={MONTHS.map((m, i) => ({ value: String(i + 1), label: m }))} /></Grid.Col>
        <Grid.Col span={{ base: 6, sm: 4 }}><TextInput label="Accounting method · stock costing" value="Accrual · weighted average" readOnly /></Grid.Col>
        <Grid.Col span={{ base: 6, sm: 4 }}><NumberInput label="Customer terms (days)" min={0} readOnly={!edit} value={p.cust_terms_days} onChange={v => setP({ ...p, cust_terms_days: Number(v) || 0 })} /></Grid.Col>
        <Grid.Col span={{ base: 6, sm: 4 }}><NumberInput label="Customer credit limit" min={0} thousandSeparator="," readOnly={!edit} value={p.cust_credit_limit} onChange={v => setP({ ...p, cust_credit_limit: Number(v) || 0 })} /></Grid.Col>
        <Grid.Col span={{ base: 6, sm: 4 }}><NumberInput label="Supplier terms (days)" min={0} readOnly={!edit} value={p.supp_terms_days} onChange={v => setP({ ...p, supp_terms_days: Number(v) || 0 })} /></Grid.Col>
      </Grid>
      {!owner && <Text size="xs" c="dimmed" mt="xs">Only the owner can change these.</Text>}
    </Paper>
  )
}

export function Settings() {
  const { me, company, companyId } = useApp(); const nav = useNavigate(); const [params, setParams] = useSearchParams()
  const owner = me!.user.role === 'admin'; const tab = params.get('tab') || 'company'
  return (
    <>
      <Group justify="space-between" mb="md"><Title order={2}>Settings</Title>
        {owner && <Button variant="light" leftSection={<IconBuildingPlus size={16} />} onClick={() => nav('/setup')}>Set up a new company</Button>}</Group>
      <Tabs value={tab} onChange={t => setParams(t === 'company' ? {} : { tab: t! }, { replace: true })} keepMounted={false}>
        <Tabs.List mb="md">
          <Tabs.Tab value="company" leftSection={<IconBuilding size={16} />}>Company</Tabs.Tab>
          <Tabs.Tab value="security" leftSection={<IconShieldLock size={16} />}>Security</Tabs.Tab>
          {owner && <Tabs.Tab value="templates" leftSection={<IconTemplate size={16} />}>Templates</Tabs.Tab>}
          {owner && <Tabs.Tab value="backup" leftSection={<IconDatabaseExport size={16} />}>Backup & reset</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="company">{companyId === 'ALL' || !company ? <Alert>Choose one company at the top first.</Alert> : <CompanySettings />}</Tabs.Panel>
        <Tabs.Panel value="security"><SecurityPanel /></Tabs.Panel>
        {owner && <Tabs.Panel value="templates">{companyId === 'ALL' || !company ? <Alert>Choose one company at the top first. Each company has its own letterhead and templates.</Alert> : <TemplatesPanel key={companyId} company={companyId} />}</Tabs.Panel>}
        {owner && <Tabs.Panel value="backup"><BackupReset /></Tabs.Panel>}
      </Tabs>
    </>
  )
}

function CompanySettings() {
  const { company, reload, me } = useApp()
  const [lock, setLock] = useState<string | null>(company?.locked_until ?? null); const [sym, setSym] = useState(company?.currency_symbol ?? '')
  const [busy, setBusy] = useState(''); const [log, setLog] = useState<any>(null)
  useEffect(() => { setLock(company?.locked_until ?? null); setSym(company?.currency_symbol ?? '') }, [company?.id])
  if (!company) return null
  const saveLock = async (v: string | null) => { await api('/company/lock', { method: 'PUT', body: { locked_until: v } }); ok(v ? `Locked up to ${fmtDate(v)}` : 'Period unlocked'); reload() }
  const reimport = async () => { setBusy('import'); try { setLog(await api(`/admin/reimport/${company.code}`, { method: 'POST' })); ok('Re-import finished'); reload() } finally { setBusy('') } }
  return (
      <Grid>
        <Grid.Col span={12}><CompanyProfile /></Grid.Col>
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
        {['SQL Account', 'Peachtree'].some(x => company.source_system?.startsWith(x)) && <Grid.Col span={12}>
          <Paper withBorder radius="md" p="md">
            <Text fw={700} mb="xs">Data from the old system</Text>
            <Text size="sm">Source: <b>{company.source_system}</b> · last imported {company.imported_at ? new Date(company.imported_at).toLocaleString() : 'never'}</Text>
            <Text size="sm" c="dimmed" mt={4} mb="sm">Re-import refreshes customers, suppliers, items, accounts and opening balances from {company.source_system}. Documents entered in MSB Ledger are kept.</Text>
            {me!.user.role === 'admin' ? <Button leftSection={<IconRefresh size={16} />} loading={busy === 'import'} onClick={reimport}>Re-import from {company.source_system}</Button> : <Text size="sm" c="dimmed">Only the owner can re-import.</Text>}
            {log && <Alert mt="sm" color="teal">Updated {log.accounts} accounts, {log.customers} customers, {log.suppliers} suppliers, {log.items} items.
              {Number(log.opening_suspense) !== 0 && ` The old system's books were out by ${log.opening_suspense}; that amount sits in Opening Balance Suspense.`}</Alert>}
          </Paper>
        </Grid.Col>}
        {me!.user.role === 'admin' && <Grid.Col span={12}><DeleteCompany /></Grid.Col>}
      </Grid>
  )
}
