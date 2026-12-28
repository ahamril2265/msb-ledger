import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Alert, Badge, Button, Grid, Group, Paper, Table, Text, Title, Timeline, Modal, Stack } from '@mantine/core'
import { IconArrowRight, IconPrinter, IconCheck, IconX, IconEdit } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, DOC_NAMES, fmtDate, qty } from '../app-context'
import { statusBadge } from './DocList'
import { useLocations } from '../components/Locations'
import PaymentModal from '../components/PaymentModal'
import PrintDialog from '../print/PrintDialog'
import { documentData } from '../print/data'

export default function DocView() {
  const { id } = useParams(); const nav = useNavigate(); const { money, company, me, can, tick } = useApp(); const [printing, setPrinting] = useState(false)
  const [d, setD] = useState<any>(null); const [confirm, setConfirm] = useState(false); const [paying, setPaying] = useState(false)
  const load = () => api(`/documents/${id}`).then(setD); const { all: places } = useLocations()
  useEffect(() => { load() }, [id, tick])
  const page = useMemo(() => d && printing ? documentData(DOC_NAMES[d.doc_type], d, { symbol: company?.currency_symbol ?? '', all: false, user: me!.user.full_name, places: places.length }) : null, [d, printing, places.length])
  if (!d) return null
  const act = async (path: string, msg: string) => { await api(`/documents/${id}/${path}`, { method: 'POST' }); ok(msg); load() }
  const convert = async (to: string) => { const r = await api(`/documents/${id}/convert/${to}`, { method: 'POST' }); ok(`${DOC_NAMES[to]} ${r.doc_no} created as a draft`); nav(`/doc/${r.id}/edit`) }
  const party = d.customer_name || d.supplier_name
  const isItems = d.lines.some((l: any) => l.item_id || l.qty > 0)
  const isST = d.doc_type === 'ST'
  const isJE = ['JE', 'OB'].includes(d.doc_type)

  return (
    <>
      {page && <PrintDialog kind={d.doc_type} data={page} onClose={() => setPrinting(false)} />}
      <Group justify="space-between" mb="md" className="no-print">
        <Group><Title order={2}>{DOC_NAMES[d.doc_type]} {d.doc_no}</Title>{statusBadge(d)}</Group>
        <Group>
          {d.status === 'draft' && <Button variant="light" leftSection={<IconEdit size={16} />} onClick={() => nav(`/doc/${id}/edit`)}>Edit</Button>}
          {d.status === 'draft' && <Button leftSection={<IconCheck size={16} />} onClick={() => act('post', 'Posted')}>{['QT', 'SO', 'PO'].includes(d.doc_type) ? 'Confirm' : 'Post'}</Button>}
          {d.can_convert_to.map((t: string) => <Button key={t} variant="light" rightSection={<IconArrowRight size={16} />} onClick={() => convert(t)}>Make {DOC_NAMES[t].toLowerCase()}</Button>)}
          {['IV', 'DN'].includes(d.doc_type) && d.status === 'posted' && Number(d.outstanding) > 0 && can('receipts') && <Button onClick={() => setPaying(true)}>Receive payment</Button>}
          {d.doc_type === 'PI' && d.status === 'posted' && Number(d.outstanding) > 0 && can('accounting') && <Button onClick={() => setPaying(true)}>Pay supplier</Button>}
          <Button variant="default" leftSection={<IconPrinter size={16} />} onClick={() => setPrinting(true)}>Print</Button>
          {d.status !== 'cancelled' && d.doc_type !== 'OB' && <Button variant="subtle" color="red" leftSection={<IconX size={16} />} onClick={() => setConfirm(true)}>Cancel</Button>}
        </Group>
      </Group>

      <Paper withBorder radius="md" p="lg" mb="md">
        <Group justify="space-between" align="flex-start">
          <div>
            <Text fw={700} size="lg">{company?.name}</Text>
            <Text size="xl" fw={700} mt="xs">{DOC_NAMES[d.doc_type]}</Text>
            <Text c="dimmed">{d.doc_no}</Text>
          </div>
          <Grid w={420} gutter={4}>
            <Grid.Col span={5}><Text c="dimmed" size="sm">Date</Text></Grid.Col><Grid.Col span={7}><Text size="sm">{fmtDate(d.doc_date)}</Text></Grid.Col>
            {party && <><Grid.Col span={5}><Text c="dimmed" size="sm">{d.customer_name ? 'Customer' : 'Supplier'}</Text></Grid.Col><Grid.Col span={7}><Text size="sm" fw={600}>{party}</Text></Grid.Col></>}
            {d.location_name && (isST || (places.length > 1 && !isJE)) && <><Grid.Col span={5}><Text c="dimmed" size="sm">{isST ? 'Moved from' : 'Stock location'}</Text></Grid.Col><Grid.Col span={7}><Text size="sm" fw={isST ? 600 : undefined}>{d.location_name}</Text></Grid.Col></>}
            {d.to_location_name && <><Grid.Col span={5}><Text c="dimmed" size="sm">Moved to</Text></Grid.Col><Grid.Col span={7}><Text size="sm" fw={600}>{d.to_location_name}</Text></Grid.Col></>}
            {d.reference && <><Grid.Col span={5}><Text c="dimmed" size="sm">Reference</Text></Grid.Col><Grid.Col span={7}><Text size="sm">{d.reference}</Text></Grid.Col></>}
            {d.source_no && <><Grid.Col span={5}><Text c="dimmed" size="sm">Created from</Text></Grid.Col><Grid.Col span={7}><Text size="sm" c="blue" className="clickable" onClick={() => nav('/doc/' + d.source_doc_id)}>{d.source_no}</Text></Grid.Col></>}
            {d.created_by_name && <><Grid.Col span={5}><Text c="dimmed" size="sm">Entered by</Text></Grid.Col><Grid.Col span={7}><Text size="sm">{d.created_by_name}</Text></Grid.Col></>}
          </Grid>
        </Group>
        {d.description && <Text mt="md">{d.description}</Text>}

        {isItems && !isJE && <Table mt="lg" verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Item</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">Qty</Table.Th><Table.Th>Unit</Table.Th>{!isST && <><Table.Th className="num">Unit price</Table.Th><Table.Th className="num">Discount</Table.Th><Table.Th className="num">Amount</Table.Th></>}</Table.Tr></Table.Thead>
          <Table.Tbody>{d.lines.map((l: any) => (
            <Table.Tr key={l.id}><Table.Td fw={600}>{l.item_code || l.account_code}</Table.Td><Table.Td>{l.description}</Table.Td><Table.Td className="num">{qty(l.qty)}</Table.Td><Table.Td>{l.uom}</Table.Td>
              {!isST && <><Table.Td className="num">{money(l.unit_price, { symbol: false })}</Table.Td><Table.Td className="num">{Number(l.discount) ? money(l.discount, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{money(l.amount, { symbol: false })}</Table.Td></>}</Table.Tr>))}
          </Table.Tbody>
        </Table>}
        {isJE && <Table mt="lg"><Table.Thead><Table.Tr><Table.Th>Account</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">Debit</Table.Th><Table.Th className="num">Credit</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{d.lines.filter((l: any) => l.account_id).map((l: any) => <Table.Tr key={l.id}><Table.Td>{l.account_code} · {l.account_name}</Table.Td><Table.Td>{l.description}</Table.Td>
            <Table.Td className="num">{Number(l.debit) ? money(l.debit, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(l.credit) ? money(l.credit, { symbol: false }) : ''}</Table.Td></Table.Tr>)}</Table.Tbody></Table>}
        {['IV', 'DN', 'PI'].includes(d.doc_type) && d.status === 'posted' && <>
          <Text fw={600} mt="lg" mb={4}>Payment history</Text>
          {d.allocations.length ? <Table fz="sm" verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>Date</Table.Th><Table.Th>{d.doc_type === 'PI' ? 'Payment' : 'Receipt'}</Table.Th><Table.Th>Method</Table.Th><Table.Th>Reference</Table.Th><Table.Th className="num">Amount</Table.Th><Table.Th className="num">Still owed</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{(() => { let owed = Number(d.total); return d.allocations.map((a: any) => { owed -= Number(a.amount); return (
              <Table.Tr key={a.id} className="clickable" onClick={() => nav('/doc/' + a.doc_id)}><Table.Td>{fmtDate(a.doc_date)}</Table.Td>
                <Table.Td fw={600}>{a.doc_no}{a.doc_type === 'CN' ? ' (credit note)' : ''}</Table.Td><Table.Td>{a.method || ''}</Table.Td><Table.Td c="dimmed">{a.reference || ''}</Table.Td>
                <Table.Td className="num">{money(a.amount, { symbol: false })}</Table.Td><Table.Td className="num">{money(owed, { symbol: false })}</Table.Td></Table.Tr>) }) })()}</Table.Tbody>
          </Table> : <Text size="sm" c="dimmed">No payments yet.</Text>}
        </>}
        {['OR', 'PV', 'CN'].includes(d.doc_type) && d.status === 'posted' && <>
          <Text fw={600} mt="lg" mb={4}>{d.doc_type === 'CN' ? 'Applied to' : 'This payment settles'}</Text>
          {d.allocations.length ? <Table fz="sm" verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>Invoice</Table.Th><Table.Th>Invoice date</Table.Th><Table.Th className="num">Invoice total</Table.Th><Table.Th className="num">Paid by this</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.allocations.map((a: any) => <Table.Tr key={a.id} className="clickable" onClick={() => nav('/doc/' + a.doc_id)}>
              <Table.Td fw={600}>{a.doc_no}</Table.Td><Table.Td>{fmtDate(a.doc_date)}</Table.Td><Table.Td className="num">{money(a.doc_total, { symbol: false })}</Table.Td><Table.Td className="num">{money(a.amount, { symbol: false })}</Table.Td></Table.Tr>)}</Table.Tbody>
          </Table> : null}
          {Number(d.unapplied) > 0 && <Text size="sm" mt={4}>{money(d.unapplied)} {d.allocations.length ? 'is' : 'was'} kept on account (not matched to an invoice).</Text>}
        </>}
        <Group justify="flex-end" mt="md"><Stack gap={2} align="flex-end">
          {!isST && <Text size="xl" fw={700}>Total {money(d.total)}</Text>}
          {['IV', 'DN', 'PI'].includes(d.doc_type) && d.status === 'posted' && <Text c={Number(d.outstanding) > 0 ? 'orange' : 'teal'} fw={600}>Outstanding {money(d.outstanding)}</Text>}
          {d.unapplied != null && d.status === 'posted' && Number(d.unapplied) > 0 && <Text c="dimmed">Not yet matched {money(d.unapplied)}</Text>}
        </Stack></Group>
      </Paper>

      <Grid className="no-print">
        {d.gl.length > 0 && <Grid.Col span={{ base: 12, md: 7 }}>
          <Paper withBorder radius="md" p="md">
            <Text fw={600} mb="xs">Ledger entries posted</Text>
            <Table fz="sm"><Table.Thead><Table.Tr><Table.Th>Account</Table.Th><Table.Th className="num">Debit</Table.Th><Table.Th className="num">Credit</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>{d.gl.map((g: any, i: number) => <Table.Tr key={i}><Table.Td>{g.code} · {g.name}<Text size="xs" c="dimmed">{g.description}</Text></Table.Td>
                <Table.Td className="num">{Number(g.debit) ? money(g.debit, { symbol: false }) : ''}</Table.Td><Table.Td className="num">{Number(g.credit) ? money(g.credit, { symbol: false }) : ''}</Table.Td></Table.Tr>)}</Table.Tbody>
            </Table>
          </Paper>
        </Grid.Col>}
        <Grid.Col span={{ base: 12, md: d.gl.length ? 5 : 12 }}>
          {d.children.length > 0 && <Paper withBorder radius="md" p="md" mb="md">
            {d.children.length > 0 && <><Text fw={600} mb="xs">Next documents</Text>
              {d.children.map((c: any) => <Group key={c.id} justify="space-between"><Text size="sm" c="blue" className="clickable" onClick={() => nav('/doc/' + c.id)}>{DOC_NAMES[c.doc_type]} {c.doc_no}</Text><Badge variant="light" color={c.status === 'posted' ? 'teal' : 'gray'}>{c.status}</Badge></Group>)}</>}
          </Paper>}
          <Paper withBorder radius="md" p="md">
            <Text fw={600} mb="xs">History</Text>
            <Timeline bulletSize={14} lineWidth={2}>{d.history.map((h: any, i: number) => <Timeline.Item key={i} title={<Text size="sm" fw={600} tt="capitalize">{h.action}</Text>}>
              <Text size="xs" c="dimmed">{h.full_name || 'System'} · {new Date(h.at).toLocaleString()}</Text></Timeline.Item>)}</Timeline>
          </Paper>
        </Grid.Col>
      </Grid>

      {['IV', 'DN', 'PI'].includes(d.doc_type) && <PaymentModal docId={d.id} opened={paying} onClose={() => setPaying(false)} onDone={load} />}
      <Modal opened={confirm} onClose={() => setConfirm(false)} title={`Cancel ${d.doc_no}?`}>
        <Text size="sm" mb="md">{d.status === 'posted' && isST ? `The goods go back to ${d.location_name}. This is recorded in the history.` : d.status === 'posted' ? 'Its ledger entries and stock movements will be reversed. This is recorded in the history.' : 'The draft will be marked as cancelled.'}</Text>
        {company?.locked_until && <Alert mb="md" color="gray">Periods up to {fmtDate(company.locked_until)} are locked.</Alert>}
        <Group justify="flex-end"><Button variant="default" onClick={() => setConfirm(false)}>Keep it</Button>
          <Button color="red" onClick={async () => { setConfirm(false); await act('cancel', `${d.doc_no} cancelled`) }}>Cancel document</Button></Group>
      </Modal>
    </>
  )
}
