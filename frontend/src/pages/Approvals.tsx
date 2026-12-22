import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ActionIcon, Alert, Badge, Button, Grid, Group, NumberInput, Paper, SegmentedControl, Table, Text, Textarea, Title, Timeline, Modal } from '@mantine/core'
import { IconCheck, IconPlus, IconTrash, IconX, IconAlertTriangle } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, fmtDate, qty as fq } from '../app-context'
import { ItemSelect } from '../components/Pickers'

export const reqBadge = (s: string) => s === 'submitted' ? <Badge color="orange" variant="light">Waiting for review</Badge>
  : s === 'approved' ? <Badge color="teal" variant="light">Approved</Badge> : <Badge color="red" variant="light">Rejected</Badge>

export function Approvals() {
  const nav = useNavigate(); const { money, companyId, tick } = useApp()
  const [status, setStatus] = useState('submitted'); const [rows, setRows] = useState<any[]>([])
  useEffect(() => { if (companyId !== 'ALL') api(`/requests?status=${status}`).then(setRows) }, [status, companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  return (
    <>
      <Title order={2} mb={4}>Order approvals</Title>
      <Text c="dimmed" mb="md">Orders submitted by field salespeople. Check, edit if needed, then approve to create a sales order.</Text>
      <Paper withBorder radius="md" p="md">
        <SegmentedControl mb="sm" value={status} onChange={setStatus} data={[{ label: 'Waiting', value: 'submitted' }, { label: 'Approved', value: 'approved' }, { label: 'Rejected', value: 'rejected' }, { label: 'All', value: '' }]} />
        <Table highlightOnHover verticalSpacing="sm">
          <Table.Thead><Table.Tr><Table.Th>Request</Table.Th><Table.Th>Submitted</Table.Th><Table.Th>Salesperson</Table.Th><Table.Th>Customer</Table.Th><Table.Th className="num">Lines</Table.Th><Table.Th className="num">Total</Table.Th><Table.Th>Status</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map(r => <Table.Tr key={r.id} className="clickable" onClick={() => nav('/approvals/' + r.id)}>
              <Table.Td fw={600}>{r.req_no}</Table.Td><Table.Td>{new Date(r.submitted_at).toLocaleString()}</Table.Td><Table.Td>{r.salesperson}</Table.Td><Table.Td>{r.customer}</Table.Td>
              <Table.Td className="num">{r.lines}</Table.Td><Table.Td className="num">{money(r.total)}</Table.Td>
              <Table.Td><Group gap={6}>{reqBadge(r.status)}{r.edited && r.status !== 'submitted' && <Badge variant="outline" color="gray">edited</Badge>}{r.sales_order_no && <Badge variant="light">{r.sales_order_no}</Badge>}</Group></Table.Td></Table.Tr>)}
            {!rows.length && <Table.Tr><Table.Td colSpan={7}><Text c="dimmed" ta="center" py="lg">No requests here.</Text></Table.Td></Table.Tr>}
          </Table.Tbody>
        </Table>
      </Paper>
    </>
  )
}

export function ApprovalReview() {
  const { id } = useParams(); const nav = useNavigate(); const { money, me } = useApp()
  const [r, setR] = useState<any>(null); const [lines, setLines] = useState<any[]>([]); const [note, setNote] = useState('')
  const [rejecting, setRejecting] = useState(false); const [busy, setBusy] = useState(false)
  const load = () => api(`/requests/${id}`).then(x => { setR(x); setLines(x.lines.map((l: any) => ({ ...l, qty: Number(l.qty), unit_price: Number(l.unit_price) }))) })
  useEffect(() => { load() }, [id])
  if (!r) return null
  const canApprove = ['admin', 'bookkeeper'].includes(me!.user.role)
  const editable = r.status === 'submitted'
  const total = lines.reduce((s, l) => s + l.qty * l.unit_price, 0)
  const body = () => ({ review_note: note || null, lines: lines.map(l => ({ item_id: l.item_id, qty: l.qty, uom: l.uom, uom_rate: Number(l.uom_rate || 1), unit_price: l.unit_price })) })
  const changed = (l: any) => l.submitted_qty == null || Number(l.submitted_qty) !== l.qty || Number(l.submitted_price) !== l.unit_price
  const addItem = async (itemId: number | null) => {
    if (!itemId) return
    const it = await api(`/items/${itemId}`)
    setLines(ls => [...ls, { item_id: it.id, item_code: it.code, description: it.description, qty: 1, uom: it.base_uom, uom_rate: 1, unit_price: Number(it.sell_price), qty_on_hand: it.qty_on_hand, base_uom: it.base_uom, submitted_qty: null }])
  }
  const go = async (path: string, msg: string, method = 'POST') => {
    setBusy(true)
    try { const x = await api(`/requests/${id}${path}`, { method, body: body() }); ok(msg + (x.doc_no ? ` · sales order ${x.doc_no}` : '')); load() } finally { setBusy(false) }
  }
  const overLimit = Number(r.credit_limit) > 0 && Number(r.customer_balance) + total > Number(r.credit_limit)

  return (
    <>
      <Group justify="space-between" mb="md">
        <Group><Title order={2}>{r.req_no}</Title>{reqBadge(r.status)}</Group>
        {r.sales_order_id && <Button variant="light" onClick={() => nav('/doc/' + r.sales_order_id)}>Open sales order {r.sales_order_no}</Button>}
      </Group>
      <Grid>
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Paper withBorder radius="md" p="md" mb="md">
            <Group justify="space-between" mb="sm">
              <div><Text c="dimmed" size="sm">Customer</Text><Text fw={700} size="lg">{r.customer}</Text></div>
              <div style={{ textAlign: 'right' }}><Text c="dimmed" size="sm">Already owes</Text><Text fw={700} size="lg">{money(r.customer_balance)}</Text>
                {Number(r.credit_limit) > 0 && <Text size="xs" c="dimmed">Credit limit {money(r.credit_limit)}</Text>}</div>
            </Group>
            {overLimit && <Alert color="orange" icon={<IconAlertTriangle size={18} />} mb="sm">This order takes the customer over their credit limit.</Alert>}
            {r.note && <Alert color="blue" variant="light" mb="sm" title={`Note from ${r.salesperson}`}>{r.note}</Alert>}
            <Table verticalSpacing={6}>
              <Table.Thead><Table.Tr><Table.Th>Item</Table.Th><Table.Th className="num">In stock</Table.Th><Table.Th w={120} className="num">Qty</Table.Th><Table.Th w={130} className="num">Price</Table.Th><Table.Th className="num">Amount</Table.Th><Table.Th w={36} /></Table.Tr></Table.Thead>
              <Table.Tbody>{lines.map((l, i) => (
                <Table.Tr key={i} style={editable && changed(l) ? { background: 'var(--mantine-color-orange-light)' } : undefined}>
                  <Table.Td><Text fw={600} size="sm">{l.item_code}</Text><Text size="xs" c="dimmed">{l.description}</Text>
                    {changed(l) && <Text size="xs" c="orange.8">{l.submitted_qty == null ? 'Added by reviewer' : `Salesperson asked: ${fq(l.submitted_qty)} @ ${money(l.submitted_price, { symbol: false })}`}</Text>}</Table.Td>
                  <Table.Td className="num"><Text size="sm" c={Number(l.qty_on_hand) < l.qty * Number(l.uom_rate || 1) ? 'red' : undefined}>{fq(l.qty_on_hand)} {l.base_uom}</Text></Table.Td>
                  <Table.Td>{editable ? <NumberInput size="sm" min={0} value={l.qty} onChange={v => setLines(ls => ls.map((x, j) => j === i ? { ...x, qty: Number(v) || 0 } : x))} hideControls styles={{ input: { textAlign: 'right' } }} /> : <Text className="num">{fq(l.qty)}</Text>}<Text size="xs" c="dimmed" ta="right">{l.uom}</Text></Table.Td>
                  <Table.Td>{editable ? <NumberInput size="sm" min={0} decimalScale={4} value={l.unit_price} onChange={v => setLines(ls => ls.map((x, j) => j === i ? { ...x, unit_price: Number(v) || 0 } : x))} hideControls styles={{ input: { textAlign: 'right' } }} /> : <Text className="num">{money(l.unit_price, { symbol: false })}</Text>}</Table.Td>
                  <Table.Td className="num" fw={600}>{money(l.qty * l.unit_price)}</Table.Td>
                  <Table.Td>{editable && <ActionIcon variant="subtle" color="gray" aria-label="Remove" onClick={() => setLines(ls => ls.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>}</Table.Td>
                </Table.Tr>))}
              </Table.Tbody>
            </Table>
            {editable && <Group mt="sm" align="flex-end"><ItemSelect w={380} size="sm" placeholder="Add another item" value={null} onChange={addItem} /><IconPlus size={16} /></Group>}
            <Group justify="flex-end" mt="md"><Text size="xl" fw={700}>Total {money(total)}</Text></Group>
          </Paper>
          {editable && canApprove && <Paper withBorder radius="md" p="md">
            <Textarea label="Note to the salesperson (optional)" value={note} onChange={e => setNote(e.currentTarget.value)} autosize minRows={2} mb="sm" />
            <Group justify="flex-end">
              <Button variant="default" loading={busy} onClick={() => go('', 'Changes saved', 'PUT')}>Save changes</Button>
              <Button color="red" variant="light" leftSection={<IconX size={16} />} onClick={() => setRejecting(true)}>Reject</Button>
              <Button leftSection={<IconCheck size={16} />} loading={busy} onClick={() => go('/approve', 'Approved')} disabled={!lines.length}>Approve & create sales order</Button>
            </Group>
          </Paper>}
          {editable && !canApprove && <Alert>Only the owner or bookkeeper can approve orders.</Alert>}
          {r.review_note && !editable && <Alert color={r.status === 'rejected' ? 'red' : 'teal'} title={`Reviewer note (${r.reviewer})`}>{r.review_note}</Alert>}
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Paper withBorder radius="md" p="md">
            <Text fw={600} mb={4}>Submitted by {r.salesperson}</Text>
            <Text size="sm" c="dimmed" mb="md">{new Date(r.submitted_at).toLocaleString()}</Text>
            <Text fw={600} mb="xs">History</Text>
            <Timeline bulletSize={14} lineWidth={2}>{r.history.map((h: any, i: number) => <Timeline.Item key={i} title={<Text size="sm" fw={600} tt="capitalize">{h.action}</Text>}>
              <Text size="xs" c="dimmed">{h.full_name} · {new Date(h.at).toLocaleString()}</Text>
              {h.action === 'edit' && h.detail?.note && <Text size="xs">{h.detail.note}</Text>}
              {h.detail?.sales_order && <Text size="xs">Sales order {h.detail.sales_order}</Text>}</Timeline.Item>)}</Timeline>
          </Paper>
        </Grid.Col>
      </Grid>
      <Modal opened={rejecting} onClose={() => setRejecting(false)} title="Reject this order?">
        <Textarea label="Reason (sent to the salesperson)" required value={note} onChange={e => setNote(e.currentTarget.value)} autosize minRows={3} data-autofocus />
        <Group justify="flex-end" mt="md"><Button variant="default" onClick={() => setRejecting(false)}>Back</Button>
          <Button color="red" disabled={!note.trim()} onClick={async () => { setRejecting(false); await go('/reject', 'Rejected') }}>Reject order</Button></Group>
      </Modal>
    </>
  )
}
