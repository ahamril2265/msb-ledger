import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Badge, Button, Group, Paper, SegmentedControl, Table, Text, TextInput, Title, Alert } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch } from '@tabler/icons-react'
import { api } from '../api'
import { useApp, DOC_NAMES, fmtDate } from '../app-context'

export const statusBadge = (d: any) => {
  if (d.status === 'cancelled') return <Badge color="gray" variant="light">Cancelled</Badge>
  if (d.status === 'draft') return <Badge color="yellow" variant="light">Draft</Badge>
  if (['IV', 'DN', 'PI'].includes(d.doc_type)) return Number(d.outstanding) <= 0 ? <Badge color="teal" variant="light">Paid</Badge>
    : d.total != null && Number(d.outstanding) < Number(d.total) ? <Badge color="yellow" variant="light">Part-paid</Badge>
    : <Badge color="orange" variant="light">Unpaid</Badge>
  if (['QT', 'SO', 'DO', 'PO', 'GR'].includes(d.doc_type)) return d.closed ? <Badge color="teal" variant="light">Done</Badge> : <Badge color="blue" variant="light">Open</Badge>
  return <Badge color="teal" variant="light">Posted</Badge>
}

const plural = (n: string) => n === 'Goods Received' ? n : n.endsWith('Entry') ? n.slice(0, -1) + 'ies' : n + 's'

export default function DocList() {
  const { type = 'IV' } = useParams(); const nav = useNavigate(); const { money, companyId, tick } = useApp()
  const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 250); const [status, setStatus] = useState('')
  const [rows, setRows] = useState<any[]>([])
  useEffect(() => {
    if (companyId === 'ALL') return
    api(`/documents?type=${type}&q=${encodeURIComponent(dq)}&status=${status}`).then(setRows).catch(() => setRows([]))
  }, [type, dq, status, companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top to work with documents. The combined view is for the dashboard and reports.</Alert>
  const invDocs = ['IV', 'DN', 'PI'].includes(type), payDocs = ['OR', 'PV', 'CN'].includes(type)
  const party = ['PO', 'GR', 'PI', 'PV'].includes(type) ? 'Supplier' : type === 'ST' ? 'Moved' : ['JE', 'TR', 'AJ'].includes(type) ? 'Description' : 'Customer'
  const name = DOC_NAMES[type]
  return (
    <>
      <Group justify="space-between" mb="md">
        <Title order={2}>{name === 'Cash Sale' ? 'Cash sales (POS)' : plural(name)}</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={() => nav('/new/' + type)}>New {name.toLowerCase()}</Button>
      </Group>
      <Paper withBorder radius="md" p="md">
        <Group mb="sm">
          <TextInput leftSection={<IconSearch size={16} />} placeholder={payDocs ? "Search receipt no., invoice no., customer or reference" : invDocs ? "Search invoice no., receipt no., customer or reference" : "Search number, customer code or name, reference"} value={q} onChange={e => setQ(e.currentTarget.value)} w={340} />
          <SegmentedControl value={status} onChange={setStatus} data={[{ label: 'All', value: '' }, { label: 'Draft', value: 'draft' }, { label: 'Posted', value: 'posted' }, { label: 'Cancelled', value: 'cancelled' }]} />
        </Group>
        <Table.ScrollContainer minWidth={invDocs || payDocs ? 900 : 760}><Table highlightOnHover verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Number</Table.Th><Table.Th>Date</Table.Th><Table.Th>{party}</Table.Th><Table.Th>{payDocs ? 'Reference' : 'From'}</Table.Th><Table.Th>Status</Table.Th>{type !== 'ST' && <Table.Th className="num">Amount</Table.Th>}
            {invDocs && <Table.Th className="num">Outstanding</Table.Th>}{invDocs && <Table.Th>Paid by</Table.Th>}
            {payDocs && <Table.Th>{type === 'CN' ? 'Applied to' : 'For invoice(s)'}</Table.Th>}</Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map(d => (
              <Table.Tr key={d.id} className="clickable" onClick={() => nav('/doc/' + d.id)}>
                <Table.Td fw={600} style={{ whiteSpace: 'nowrap' }}>{d.doc_no}</Table.Td><Table.Td style={{ whiteSpace: 'nowrap' }}>{fmtDate(d.doc_date)}</Table.Td>
                <Table.Td>{type === 'ST' ? <>{d.location_name} → {d.to_location_name}{d.description && <Text size="xs" c="dimmed">{d.description}</Text>}</> : d.party || <Text span c="dimmed">{d.description || (type === 'CS' ? 'Walk-in customer' : '')}</Text>}</Table.Td>
                <Table.Td c="dimmed">{payDocs ? (d.reference || '') : (d.source_no || d.reference || '')}</Table.Td><Table.Td>{statusBadge(d)}</Table.Td>
                {type !== 'ST' && <Table.Td className="num">{money(d.total)}</Table.Td>}
                {invDocs && <Table.Td className="num">{d.status === 'posted' ? money(d.outstanding) : ''}</Table.Td>}
                {invDocs && <Table.Td><Text size="xs">{(d.paid_by || []).map((p: any) => `${p.doc_no} (${money(p.amount, { symbol: false })})`).join(', ')}</Text></Table.Td>}
                {payDocs && <Table.Td><Text size="xs">{(d.pays || []).map((p: any) => `${p.doc_no} (${money(p.amount, { symbol: false })})`).join(', ')}</Text>
                  {d.status === 'posted' && Number(d.unapplied) > 0 && <Badge size="xs" color="grape" variant="light">{money(d.unapplied)} on account</Badge>}</Table.Td>}
              </Table.Tr>
            ))}
            {!rows.length && <Table.Tr><Table.Td colSpan={7}><Text c="dimmed" ta="center" py="lg">Nothing here yet.</Text></Table.Td></Table.Tr>}
          </Table.Tbody>
        </Table></Table.ScrollContainer>
      </Paper>
    </>
  )
}
