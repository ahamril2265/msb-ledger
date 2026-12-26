import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ActionIcon, Alert, Badge, Button, Grid, Group, NumberInput, Paper, Switch, Table, Text, TextInput, Title, Stack } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch, IconTrash, IconBarcode } from '@tabler/icons-react'
import { api, ok } from '../api'
import { CategoryManager, CategorySelect } from '../components/Categories'
import { Places, useLocations } from '../components/Locations'
import { useApp, DOC_NAMES, fmtDate, qty as fq } from '../app-context'

export function Items() {
  const nav = useNavigate(); const { money, me, companyId, can, tick } = useApp()
  const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 250); const [low, setLow] = useState(false); const [rows, setRows] = useState<any[]>([]); const [cats, setCats] = useState(false)
  useEffect(() => { if (companyId !== 'ALL') api(`/items?q=${encodeURIComponent(dq)}&low=${low}`).then(setRows) }, [dq, low, companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  const cost = me!.sees_cost
  return (
    <>
      <Group justify="space-between" mb="md"><Title order={2}>Items & stock</Title>
        <Group>{can('stock') && <Button variant="default" onClick={() => setCats(true)}>Categories</Button>}{can('purchases') && <Button variant="light" onClick={() => nav('/new/GR')}>Receive goods</Button>}{can('stock') && <Button leftSection={<IconPlus size={16} />} onClick={() => nav('/items/new')}>New item</Button>}</Group></Group>
      <Paper withBorder radius="md" p="md">
        <Group mb="sm"><TextInput leftSection={<IconSearch size={16} />} placeholder="Search code, description or scan barcode" value={q} onChange={e => setQ(e.currentTarget.value)} w={380} />
          <Switch label="Only items to reorder" checked={low} onChange={e => setLow(e.currentTarget.checked)} /></Group>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Code</Table.Th><Table.Th>Description</Table.Th><Table.Th>Category</Table.Th><Table.Th className="num">In stock</Table.Th><Table.Th className="num">Reorder at</Table.Th>
            <Table.Th className="num">Price ({'base unit'})</Table.Th>{cost && <Table.Th className="num">Avg cost</Table.Th>}{cost && <Table.Th className="num">Stock value</Table.Th>}</Table.Tr></Table.Thead>
          <Table.Tbody>{rows.map(r => {
            const isLow = Number(r.reorder_level) > 0 && Number(r.qty_on_hand) <= Number(r.reorder_level)
            return (
              <Table.Tr key={r.id} className="clickable" onClick={() => nav('/items/' + r.id)}>
                <Table.Td fw={600}>{r.code}</Table.Td><Table.Td>{r.description}</Table.Td><Table.Td c="dimmed">{r.item_group}</Table.Td>
                <Table.Td className="num"><Group gap={6} justify="flex-end" wrap="nowrap">{isLow && <Badge size="xs" color="orange">Reorder</Badge>}<span>{fq(r.qty_on_hand)} {r.base_uom}</span></Group><Places item={r} /></Table.Td>
                <Table.Td className="num" c="dimmed">{Number(r.reorder_level) ? fq(r.reorder_level) : ''}</Table.Td>
                <Table.Td className="num">{money(r.sell_price, { symbol: false })}</Table.Td>
                {cost && <Table.Td className="num">{Number(r.avg_cost).toFixed(4)}</Table.Td>}{cost && <Table.Td className="num">{money(r.stock_value, { symbol: false })}</Table.Td>}
              </Table.Tr>)
          })}</Table.Tbody>
        </Table>
      </Paper>
      <CategoryManager opened={cats} onClose={() => setCats(false)} onChanged={() => api(`/items?q=${encodeURIComponent(dq)}&low=${low}`).then(setRows)} />
    </>
  )
}

export function ItemView() {
  const { id } = useParams(); const nav = useNavigate(); const { money, me, can, tick } = useApp(); const [it, setIt] = useState<any>(null); const locs = useLocations()
  useEffect(() => { api(`/items/${id}`).then(setIt) }, [id, tick])
  if (!it) return null
  const cost = me!.sees_cost
  return (
    <>
      <Group justify="space-between" mb="md"><div><Title order={2}>{it.description}</Title><Text c="dimmed">{it.code}{it.item_group ? ' · ' + it.item_group : ''}{it.barcode ? ' · barcode ' + it.barcode : ''}</Text></div>
        <Group>{can('stock') && locs.many && <Button variant="light" onClick={() => nav('/new/ST?item=' + it.id)}>Move stock</Button>}{can('stock') && <Button variant="light" onClick={() => nav('/new/AJ')}>Adjust stock</Button>}{can('stock') && <Button variant="default" onClick={() => nav('/items/new?edit=' + it.id)}>Edit</Button>}</Group></Group>
      <Grid mb="md">
        <Grid.Col span={{ base: 6, md: 3 }}><Paper withBorder radius="md" p="md"><Text size="sm" c="dimmed">In stock</Text><Text className="kpi-value">{fq(it.qty_on_hand)} {it.base_uom}</Text>
          {Number(it.reorder_level) > 0 && <Text size="xs" c={Number(it.qty_on_hand) <= Number(it.reorder_level) ? 'orange' : 'dimmed'}>Reorder at {fq(it.reorder_level)}</Text>}
          {locs.all.length > 1 && (it.locations || []).map((l: any) => <Group key={l.id} justify="space-between" gap={6}><Text size="sm" c="dimmed">{l.name}</Text><Text size="sm" fw={600}>{fq(l.qty)}</Text></Group>)}</Paper></Grid.Col>
        {cost && <Grid.Col span={{ base: 6, md: 3 }}><Paper withBorder radius="md" p="md"><Text size="sm" c="dimmed">Average cost</Text><Text className="kpi-value">{money(it.avg_cost)}</Text><Text size="xs" c="dimmed">weighted average per {it.base_uom}</Text></Paper></Grid.Col>}
        {cost && <Grid.Col span={{ base: 6, md: 3 }}><Paper withBorder radius="md" p="md"><Text size="sm" c="dimmed">Stock value</Text><Text className="kpi-value">{money(it.stock_value)}</Text></Paper></Grid.Col>}
        <Grid.Col span={{ base: 6, md: 3 }}><Paper withBorder radius="md" p="md"><Text size="sm" c="dimmed">Selling units</Text>
          {it.uoms.map((u: any) => <Text key={u.uom} size="sm">{u.uom}{Number(u.rate) !== 1 ? ` (${fq(u.rate)} ${it.base_uom})` : ''}: <b>{money(u.price)}</b>{u.barcode ? <Text span c="dimmed" size="xs"> · {u.barcode}</Text> : null}</Text>)}</Paper></Grid.Col>
      </Grid>
      {cost && it.moves && <Paper withBorder radius="md" p="md">
        <Text fw={600} mb="xs">Stock card (every movement, newest first)</Text>
        <Table highlightOnHover verticalSpacing={4} fz="sm">
          <Table.Thead><Table.Tr><Table.Th>Date</Table.Th><Table.Th>Document</Table.Th>{locs.all.length > 1 && <Table.Th>Location</Table.Th>}<Table.Th className="num">In / out</Table.Th><Table.Th className="num">Unit cost</Table.Th><Table.Th className="num">Value</Table.Th><Table.Th className="num">{locs.all.length > 1 ? 'Balance (all places)' : 'Balance'}</Table.Th><Table.Th className="num">Avg cost after</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{it.moves.map((m: any, i: number) => (
            <Table.Tr key={i} className="clickable" onClick={() => nav('/doc/' + m.document_id)}><Table.Td>{fmtDate(m.move_date)}</Table.Td><Table.Td>{DOC_NAMES[m.doc_type]} {m.doc_no}</Table.Td>{locs.all.length > 1 && <Table.Td>{m.location}</Table.Td>}
              <Table.Td className="num" c={Number(m.qty) < 0 ? 'red.7' : 'teal.7'}>{Number(m.qty) > 0 ? '+' : ''}{fq(m.qty)}</Table.Td><Table.Td className="num">{Number(m.unit_cost).toFixed(4)}</Table.Td>
              <Table.Td className="num">{money(m.value, { symbol: false })}</Table.Td><Table.Td className="num">{fq(m.qty_after)}</Table.Td><Table.Td className="num">{Number(m.avg_cost_after).toFixed(4)}</Table.Td></Table.Tr>))}
          </Table.Tbody>
        </Table>
      </Paper>}
    </>
  )
}

export function ItemForm() {
  const nav = useNavigate(); const editId = new URLSearchParams(window.location.search).get('edit')
  const [f, setF] = useState<any>({ code: '', description: '', item_group: '', base_uom: 'PCS', sell_price: 0, barcode: '', reorder_level: 0, uoms: [] })
  useEffect(() => { if (editId) api(`/items/${editId}`).then(it => setF({ ...it, sell_price: Number(it.sell_price), reorder_level: Number(it.reorder_level), uoms: it.uoms.filter((u: any) => Number(u.rate) !== 1).map((u: any) => ({ ...u, rate: Number(u.rate), price: Number(u.price) })) })) }, [editId])
  const save = async () => { const r = await api('/items', { body: f }); ok('Item saved'); nav('/items/' + r.id) }
  return (
    <>
      <Title order={2} mb="md">{editId ? 'Edit item' : 'New item'}</Title>
      <Paper withBorder radius="md" p="md" maw={760}>
        <Stack>
          <Group grow><TextInput label="Code" required value={f.code} onChange={e => setF({ ...f, code: e.currentTarget.value })} disabled={!!editId} />
            <CategorySelect value={f.item_group || null} onChange={v => setF({ ...f, item_group: v || '' })} /></Group>
          <TextInput label="Description" required value={f.description} onChange={e => setF({ ...f, description: e.currentTarget.value })} />
          <Group grow><TextInput label="Base unit" required value={f.base_uom} onChange={e => setF({ ...f, base_uom: e.currentTarget.value.toUpperCase() })} />
            <NumberInput label="Selling price per base unit" min={0} decimalScale={4} value={f.sell_price} onChange={v => setF({ ...f, sell_price: Number(v) || 0 })} />
            <TextInput label="Barcode" leftSection={<IconBarcode size={16} />} value={f.barcode || ''} onChange={e => setF({ ...f, barcode: e.currentTarget.value })} />
            <NumberInput label="Reorder when stock falls to" min={0} value={f.reorder_level} onChange={v => setF({ ...f, reorder_level: Number(v) || 0 })} /></Group>
          <Text fw={600}>Bigger packs (e.g. BAG of 300)</Text>
          {f.uoms.map((u: any, i: number) => <Group key={i} grow align="flex-end">
            <TextInput label="Unit" value={u.uom} onChange={e => setF({ ...f, uoms: f.uoms.map((x: any, j: number) => j === i ? { ...x, uom: e.currentTarget.value.toUpperCase() } : x) })} />
            <NumberInput label={`How many ${f.base_uom}`} min={1} value={u.rate} onChange={v => setF({ ...f, uoms: f.uoms.map((x: any, j: number) => j === i ? { ...x, rate: Number(v) || 1 } : x) })} />
            <NumberInput label="Price" min={0} decimalScale={4} value={u.price} onChange={v => setF({ ...f, uoms: f.uoms.map((x: any, j: number) => j === i ? { ...x, price: Number(v) || 0 } : x) })} />
            <TextInput label="Barcode" value={u.barcode || ''} onChange={e => setF({ ...f, uoms: f.uoms.map((x: any, j: number) => j === i ? { ...x, barcode: e.currentTarget.value } : x) })} />
            <ActionIcon variant="subtle" color="gray" mb={4} aria-label="Remove unit" onClick={() => setF({ ...f, uoms: f.uoms.filter((_: any, j: number) => j !== i) })}><IconTrash size={16} /></ActionIcon></Group>)}
          <Button variant="light" w={160} size="xs" leftSection={<IconPlus size={14} />} onClick={() => setF({ ...f, uoms: [...f.uoms, { uom: '', rate: 12, price: 0, barcode: '' }] })}>Add pack size</Button>
          <Group justify="flex-end"><Button variant="default" onClick={() => nav(-1)}>Cancel</Button><Button onClick={save} disabled={!f.code || !f.description}>Save item</Button></Group>
        </Stack>
      </Paper>
    </>
  )
}
