import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Alert, Button, Grid, Group, Modal, NumberInput, Paper, Table, Text, TextInput, Title, Stack } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, DOC_NAMES, fmtDate } from '../app-context'
import { statusBadge } from './DocList'

function NewParty({ kind, opened, onClose, onSaved }: { kind: 'customers' | 'suppliers'; opened: boolean; onClose: () => void; onSaved: () => void }) {
  const { company } = useApp()
  const defaults = () => ({ code: '', name: '', phone: '', address: '', city: '', credit_limit: kind === 'customers' ? Number(company?.cust_credit_limit ?? 0) : 0,
    credit_term_days: (kind === 'customers' ? company?.cust_terms_days : company?.supp_terms_days) ?? 30 })
  const [f, setF] = useState<any>(defaults)
  useEffect(() => { if (opened) setF(defaults()) }, [opened, company?.id])
  const save = async () => { await api('/' + kind, { body: f }); ok('Saved'); onSaved(); onClose() }
  return (
    <Modal opened={opened} onClose={onClose} title={kind === 'customers' ? 'New customer' : 'New supplier'}>
      <Stack>
        <TextInput label="Code" required value={f.code} onChange={e => setF({ ...f, code: e.currentTarget.value })} />
        <TextInput label="Name" required value={f.name} onChange={e => setF({ ...f, name: e.currentTarget.value })} />
        <TextInput label="Phone" value={f.phone} onChange={e => setF({ ...f, phone: e.currentTarget.value })} />
        <TextInput label="Address" value={f.address} onChange={e => setF({ ...f, address: e.currentTarget.value })} />
        <Group grow>
          {kind === 'customers' && <NumberInput label="Credit limit" min={0} value={f.credit_limit} onChange={v => setF({ ...f, credit_limit: Number(v) || 0 })} />}
          <NumberInput label="Payment terms (days)" min={0} value={f.credit_term_days} onChange={v => setF({ ...f, credit_term_days: Number(v) || 0 })} /></Group>
        <Text size="xs" c="dimmed">A ledger account is created for them automatically under {kind === 'customers' ? 'Trade Debtors' : 'Trade Creditors'}.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.code || !f.name}>Save</Button></Group>
      </Stack>
    </Modal>
  )
}

function PartyList({ kind }: { kind: 'customers' | 'suppliers' }) {
  const nav = useNavigate(); const { money, companyId, can, tick } = useApp()
  const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 250); const [rows, setRows] = useState<any[]>([]); const [adding, setAdding] = useState(false)
  const load = () => api(`/${kind}?q=${encodeURIComponent(dq)}`).then(setRows)
  useEffect(() => { if (companyId !== 'ALL') load() }, [dq, companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  const sign = kind === 'customers' ? 1 : -1
  return (
    <>
      <Group justify="space-between" mb="md"><Title order={2}>{kind === 'customers' ? 'Customers' : 'Suppliers'}</Title>
        {(kind === 'suppliers' || can('customers')) && <Button leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>New {kind === 'customers' ? 'customer' : 'supplier'}</Button>}</Group>
      <Paper withBorder radius="md" p="md">
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Search name or code" value={q} onChange={e => setQ(e.currentTarget.value)} w={340} mb="sm" />
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Code</Table.Th><Table.Th>Name</Table.Th><Table.Th>Phone</Table.Th>{kind === 'customers' && <Table.Th className="num">Credit limit</Table.Th>}<Table.Th className="num">{kind === 'customers' ? 'Owes us' : 'We owe'}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{rows.map(r => (
            <Table.Tr key={r.id} className={kind === 'customers' ? 'clickable' : ''} onClick={() => kind === 'customers' && nav('/customers/' + r.id)}>
              <Table.Td fw={600}>{r.code}</Table.Td><Table.Td>{r.name}</Table.Td><Table.Td c="dimmed">{r.phone}</Table.Td>
              {kind === 'customers' && <Table.Td className="num">{Number(r.credit_limit) ? money(r.credit_limit) : ''}</Table.Td>}
              <Table.Td className="num" fw={600}>{money(sign * Number(r.balance))}</Table.Td></Table.Tr>))}
          </Table.Tbody>
        </Table>
      </Paper>
      <NewParty kind={kind} opened={adding} onClose={() => setAdding(false)} onSaved={load} />
    </>
  )
}

export const Customers = () => <PartyList kind="customers" />
export const Suppliers = () => <PartyList kind="suppliers" />

export function CustomerView() {
  const { id } = useParams(); const nav = useNavigate(); const { money, tick } = useApp()
  const [c, setC] = useState<any>(null); const [docs, setDocs] = useState<any[]>([])
  useEffect(() => {
    api(`/customers/${id}`).then(setC)
    api(`/documents?type=QT,SO,DO,IV,CS,CN,DN,OR&party_id=${id}`).then(setDocs)
  }, [id, tick])
  if (!c) return null
  const opened = c.open_documents.reduce((s: number, d: any) => s + Number(d.outstanding), 0)
  return (
    <>
      <Group justify="space-between" mb="md"><div><Title order={2}>{c.name}</Title><Text c="dimmed">{c.code}{c.city ? ' · ' + c.city : ''}{c.phone ? ' · ' + c.phone : ''}</Text></div>
        <Group><Button variant="default" onClick={() => nav(`/reports/customer-statement?party=${c.id}`)}>Statement</Button><Button variant="light" onClick={() => nav('/new/IV')}>New invoice</Button><Button onClick={() => nav('/new/OR')}>Receive payment</Button></Group></Group>
      <Grid mb="md">
        {[['Owes us', money(c.balance)], ['Overdue', money(c.overdue)], ['Credit limit', Number(c.credit_limit) ? money(c.credit_limit) : 'None'], ['Payment terms', `${c.credit_term_days} days`]].map(([k, v]) => (
          <Grid.Col key={k} span={{ base: 6, md: 3 }}><Paper withBorder radius="md" p="md"><Text size="sm" c="dimmed">{k}</Text><Text className="kpi-value">{v}</Text></Paper></Grid.Col>))}
      </Grid>
      {Number(c.balance) - opened > 0.005 && <Alert mb="md" variant="light">{money(Number(c.balance) - opened)} of the balance was brought forward from the old system as an opening balance.</Alert>}
      <Paper withBorder radius="md" p="md">
        <Text fw={600} mb="xs">Documents</Text>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Type</Table.Th><Table.Th>Number</Table.Th><Table.Th>Date</Table.Th><Table.Th>Status</Table.Th><Table.Th className="num">Amount</Table.Th><Table.Th className="num">Outstanding</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{docs.map(d => (
            <Table.Tr key={d.id} className="clickable" onClick={() => nav('/doc/' + d.id)}><Table.Td>{DOC_NAMES[d.doc_type]}</Table.Td><Table.Td fw={600}>{d.doc_no}</Table.Td><Table.Td>{fmtDate(d.doc_date)}</Table.Td>
              <Table.Td>{statusBadge(d)}</Table.Td><Table.Td className="num">{money(d.total)}</Table.Td><Table.Td className="num">{['IV', 'DN'].includes(d.doc_type) && d.status === 'posted' ? money(d.outstanding) : ''}</Table.Td></Table.Tr>))}
            {!docs.length && <Table.Tr><Table.Td colSpan={6}><Text c="dimmed" ta="center" py="md">No documents yet in MSB Ledger.</Text></Table.Td></Table.Tr>}
          </Table.Tbody>
        </Table>
      </Paper>
    </>
  )
}
