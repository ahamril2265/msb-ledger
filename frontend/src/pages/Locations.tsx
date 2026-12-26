import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Badge, Button, Group, Menu, Modal, Paper, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { IconDots, IconPlus, IconTransfer } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp } from '../app-context'
import { useLocations, type Loc } from '../components/Locations'

/** The places the company keeps stock: warehouse, shop, van. */
export default function Locations() {
  const nav = useNavigate(); const { companyId } = useApp(); const { all, active, reload } = useLocations()
  const [edit, setEdit] = useState<{ id: number | null; name: string } | null>(null); const [err, setErr] = useState('')
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  const run = async (fn: () => Promise<any>, msg: string) => { try { await fn(); ok(msg); await reload() } catch { /* shown */ } }
  const put = (l: Loc, body: any, msg: string) => run(() => api(`/stock-locations/${l.id}`, { method: 'PUT', body }), msg)
  const save = async () => {
    setErr('')
    try {
      if (edit!.id) await api(`/stock-locations/${edit!.id}`, { method: 'PUT', body: { name: edit!.name }, quiet: true })
      else await api('/stock-locations', { body: { name: edit!.name }, quiet: true })
      ok(edit!.id ? 'Location renamed' : `${edit!.name.trim()} added`); setEdit(null); reload()
    } catch (e: any) { setErr(e.message) }
  }
  return (
    <>
      <Group justify="space-between" mb="md"><Title order={2}>Stock locations</Title>
        <Group><Button variant="light" leftSection={<IconTransfer size={16} />} disabled={active.length < 2} onClick={() => nav('/new/ST')}>Move stock</Button>
          <Button leftSection={<IconPlus size={16} />} onClick={() => { setErr(''); setEdit({ id: null, name: '' }) }}>New location</Button></Group></Group>
      <Paper withBorder radius="md" p="md" maw={860}>
        <Text size="sm" c="dimmed" mb="sm">The places you keep goods, such as a warehouse, a shop or a van. Receiving, selling and adjusting use the default location unless you choose another. Move goods between places with a stock transfer.</Text>
        <Table verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Location</Table.Th><Table.Th className="num">Items in stock</Table.Th><Table.Th w={60} /></Table.Tr></Table.Thead>
          <Table.Tbody>{all.map(l => (
            <Table.Tr key={l.id} opacity={l.active ? 1 : 0.6}>
              <Table.Td><Group gap={8}><Text fw={600}>{l.name}</Text>{l.is_default && <Badge size="sm" variant="light">Default</Badge>}{l.is_till && <Badge size="sm" variant="light" color="teal">Till</Badge>}{!l.active && <Badge size="sm" variant="light" color="gray">Switched off</Badge>}</Group></Table.Td>
              <Table.Td className="num">{l.items || ''}</Table.Td>
              <Table.Td><Menu position="bottom-end" withinPortal><Menu.Target><Button variant="subtle" color="gray" size="compact-sm" aria-label={`Options for ${l.name}`}><IconDots size={18} /></Button></Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item onClick={() => { setErr(''); setEdit({ id: l.id, name: l.name }) }}>Rename</Menu.Item>
                  {l.active && !l.is_default && <Menu.Item onClick={() => put(l, { is_default: true }, `${l.name} is now the default`)}>Make it the default</Menu.Item>}
                  {l.active && <Menu.Item onClick={() => put(l, { is_till: !l.is_till }, l.is_till ? `The till no longer starts at ${l.name}` : `The till now sells from ${l.name}`)}>{l.is_till ? 'Stop using it for the till' : 'Use it for the till'}</Menu.Item>}
                  {!l.is_default && <Menu.Item onClick={() => put(l, { active: !l.active }, l.active ? `${l.name} switched off` : `${l.name} switched on`)}>{l.active ? 'Switch off' : 'Switch on'}</Menu.Item>}
                  {!l.used && <Menu.Item color="red" onClick={() => run(() => api(`/stock-locations/${l.id}`, { method: 'DELETE' }), `${l.name} deleted`)}>Delete</Menu.Item>}
                </Menu.Dropdown></Menu></Table.Td>
            </Table.Tr>))}</Table.Tbody>
        </Table>
      </Paper>
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Rename location' : 'New stock location'}>
        <form onSubmit={e => { e.preventDefault(); if (edit?.name.trim()) save() }}><Stack>
          <TextInput label="Name" placeholder="e.g. Shop, Van 1" maxLength={40} value={edit?.name || ''} onChange={e => setEdit({ ...edit!, name: e.currentTarget.value })} error={err || undefined} data-autofocus />
          <Group justify="flex-end"><Button variant="default" onClick={() => setEdit(null)}>Cancel</Button><Button type="submit" disabled={!edit?.name.trim()}>Save</Button></Group>
        </Stack></form>
      </Modal>
    </>
  )
}
