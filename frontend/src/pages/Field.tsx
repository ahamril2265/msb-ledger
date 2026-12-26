import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ActionIcon, Alert, Badge, Button, Card, Group, NumberInput, Paper, Select, Stack, Text, TextInput, Textarea, Title, UnstyledButton, Divider } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconSearch, IconPlus, IconMinus, IconTrash, IconArrowLeft, IconLogout, IconShieldLock, IconClipboardList, IconShoppingCartPlus } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, qty as fq } from '../app-context'
import { CustomerSelect } from '../components/Pickers'
import { Places } from '../components/Locations'
import ThemeToggle from '../components/ThemeToggle'
import { TwoStepModal } from '../components/TwoStep'
import { useDisclosure } from '@mantine/hooks'
import { reqBadge } from './Approvals'

function Shell({ title, back, children }: { title: string; back?: string; children: any }) {
  const nav = useNavigate(); const { me, companyId, setCompanyId, logout } = useApp()
  const [mfaOpen, { open: openMfa, close: closeMfa }] = useDisclosure()
  return (
    <div className="field-shell">
      <Paper p="sm" radius={0} bg="blue.7" c="white" style={{ position: 'sticky', top: 0, zIndex: 10 }}>
        <Group justify="space-between" wrap="nowrap">
          <Group gap={6} wrap="nowrap">{back && <ActionIcon variant="transparent" c="white" onClick={() => nav(back)} aria-label="Back"><IconArrowLeft /></ActionIcon>}
            <div><Text fw={700}>{title}</Text><Text size="xs" opacity={0.85}>{me!.user.full_name}</Text></div></Group>
          <Group gap={4} wrap="nowrap">
            <ThemeToggle variant="transparent" color="white" />
            <Select size="xs" w={130} searchable selectFirstOptionOnChange value={companyId} allowDeselect={false} onChange={v => setCompanyId(v!)} data={me!.companies.map(c => ({ value: String(c.id), label: c.code[0] + c.code.slice(1).toLowerCase() }))} aria-label="Company" />
            <ActionIcon variant="transparent" c="white" onClick={openMfa} aria-label="Two-step sign-in"><IconShieldLock size={20} /></ActionIcon>
            <ActionIcon variant="transparent" c="white" onClick={logout} aria-label="Sign out"><IconLogout size={20} /></ActionIcon>
          </Group>
        </Group>
      </Paper>
      <div style={{ padding: 12 }}>{children}</div>
      <TwoStepModal opened={mfaOpen} onClose={closeMfa} />
    </div>
  )
}

function StockSearch({ onAdd }: { onAdd?: (it: any) => void }) {
  const { money, companyId, tick } = useApp()
  const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 250); const [rows, setRows] = useState<any[]>([])
  useEffect(() => { api(`/items?q=${encodeURIComponent(dq)}`).then(r => setRows(r.slice(0, 40))) }, [dq, companyId, tick])
  return (
    <>
      <TextInput size="md" leftSection={<IconSearch size={18} />} placeholder="Search item, code or barcode" value={q} onChange={e => setQ(e.currentTarget.value)} mb="sm" />
      <Stack gap={8}>
        {rows.map(it => {
          const low = Number(it.qty_on_hand) <= Number(it.reorder_level) && Number(it.reorder_level) > 0
          return (
            <Card key={it.id} withBorder padding="sm" radius="md">
              <Group justify="space-between" wrap="nowrap" align="flex-start">
                <div style={{ minWidth: 0 }}>
                  <Text fw={600} size="sm" lineClamp={2}>{it.description}</Text>
                  <Text size="xs" c="dimmed">{it.code}</Text>
                  <Group gap={6} mt={6}>
                    <Badge color={Number(it.qty_on_hand) <= 0 ? 'red' : low ? 'orange' : 'teal'} variant="light">{fq(it.qty_on_hand)} {it.base_uom} in stock</Badge>
                  </Group>
                  <Places item={it} />
                  <Text size="xs" c="dimmed" mt={4}>{(it.uoms || []).filter((u: any) => Number(u.price) > 0).map((u: any) => `${u.uom} ${money(u.price)}`).join(' · ') || money(it.sell_price)}</Text>
                </div>
                {onAdd && <ActionIcon size="lg" radius="xl" onClick={() => onAdd(it)} aria-label={`Add ${it.code}`}><IconPlus size={18} /></ActionIcon>}
              </Group>
            </Card>)
        })}
      </Stack>
    </>
  )
}

export function FieldHome() {
  const nav = useNavigate()
  return (
    <Shell title="MSB Ledger · Field sales">
      <Group grow mb="md">
        <Button size="lg" leftSection={<IconShoppingCartPlus />} onClick={() => nav('/order')}>New order</Button>
        <Button size="lg" variant="light" leftSection={<IconClipboardList />} onClick={() => nav('/mine')}>My orders</Button>
      </Group>
      <Title order={4} mb="xs">Check stock</Title>
      <StockSearch />
    </Shell>
  )
}

export function FieldOrder() {
  const nav = useNavigate(); const { money } = useApp()
  const [cust, setCust] = useState<any>(null); const [lines, setLines] = useState<any[]>([]); const [note, setNote] = useState(''); const [busy, setBusy] = useState(false)
  const [adding, setAdding] = useState(false)
  const add = (it: any) => {
    const u = (it.uoms || []).find((x: any) => Number(x.price) > 0) || { uom: it.base_uom, rate: 1, price: it.sell_price }
    setLines(ls => ls.find(l => l.item_id === it.id) ? ls.map(l => l.item_id === it.id ? { ...l, qty: l.qty + 1 } : l)
      : [...ls, { item_id: it.id, code: it.code, description: it.description, uoms: it.uoms || [], uom: u.uom, uom_rate: Number(u.rate), unit_price: Number(u.price), qty: 1, stock: it.qty_on_hand, base: it.base_uom }])
    ok(`${it.code} added`); setAdding(false)
  }
  const total = lines.reduce((s, l) => s + l.qty * l.unit_price, 0)
  const submit = async () => {
    setBusy(true)
    try {
      const r = await api('/requests', { body: { customer_id: cust.id, note, lines: lines.map(l => ({ item_id: l.item_id, qty: l.qty, uom: l.uom, uom_rate: l.uom_rate, unit_price: l.unit_price })) } })
      ok(`Order ${r.req_no} sent for approval`); nav('/mine')
    } finally { setBusy(false) }
  }
  if (adding) return <Shell title="Add item" back="/order"><Button variant="subtle" mb="sm" onClick={() => setAdding(false)} leftSection={<IconArrowLeft size={16} />}>Back to order</Button><StockSearch onAdd={add} /></Shell>
  return (
    <Shell title="New order" back="/">
      <Stack>
        <Paper withBorder p="sm" radius="md">
          <CustomerSelect label="Customer" size="md" value={cust?.id ?? null} onChange={(_, row) => setCust(row)} />
          {cust && <Group justify="space-between" mt="xs"><Text size="sm" c="dimmed">Already owes</Text><Text fw={700}>{money(cust.balance)}</Text></Group>}
          {cust && Number(cust.credit_limit) > 0 && Number(cust.balance) + total > Number(cust.credit_limit) && <Alert color="orange" mt="xs" p="xs">Over credit limit of {money(cust.credit_limit)}</Alert>}
        </Paper>
        {lines.map((l, i) => (
          <Paper key={l.item_id} withBorder p="sm" radius="md">
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <div style={{ minWidth: 0 }}><Text fw={600} size="sm" lineClamp={2}>{l.description}</Text><Text size="xs" c="dimmed">{l.code} · {fq(l.stock)} {l.base} in stock</Text></div>
              <ActionIcon variant="subtle" color="gray" onClick={() => setLines(ls => ls.filter((_, j) => j !== i))} aria-label="Remove"><IconTrash size={18} /></ActionIcon>
            </Group>
            <Group mt="xs" justify="space-between" wrap="nowrap">
              <Group gap={6} wrap="nowrap">
                <ActionIcon size="lg" variant="light" onClick={() => setLines(ls => ls.map((x, j) => j === i ? { ...x, qty: Math.max(1, x.qty - 1) } : x))} aria-label="Less"><IconMinus size={16} /></ActionIcon>
                <NumberInput w={70} min={1} value={l.qty} onChange={v => setLines(ls => ls.map((x, j) => j === i ? { ...x, qty: Number(v) || 1 } : x))} hideControls styles={{ input: { textAlign: 'center' } }} />
                <ActionIcon size="lg" variant="light" onClick={() => setLines(ls => ls.map((x, j) => j === i ? { ...x, qty: x.qty + 1 } : x))} aria-label="More"><IconPlus size={16} /></ActionIcon>
                {l.uoms.length > 1 ? <Select w={110} searchable selectFirstOptionOnChange value={l.uom} allowDeselect={false} comboboxProps={{ width: 180 }} data={l.uoms.map((u: any) => ({ value: u.uom, label: Number(u.rate) === 1 ? u.uom : `${u.uom} (${Number(u.rate)} ${l.base})` }))} onChange={v => { const u = l.uoms.find((x: any) => x.uom === v); setLines(ls => ls.map((x, j) => j === i ? { ...x, uom: v, uom_rate: Number(u.rate), unit_price: Number(u.price) } : x)) }} /> : <Text size="sm">{l.uom}</Text>}
              </Group>
              <Text fw={700}>{money(l.qty * l.unit_price)}</Text>
            </Group>
          </Paper>
        ))}
        <Button variant="light" size="md" leftSection={<IconPlus />} onClick={() => setAdding(true)}>Add item</Button>
        <Textarea label="Note for the office (optional)" value={note} onChange={e => setNote(e.currentTarget.value)} autosize minRows={2} />
        <Divider />
        <Group justify="space-between"><Text size="lg">Total</Text><Text size="xl" fw={700}>{money(total)}</Text></Group>
        <Button size="lg" loading={busy} disabled={!cust || !lines.length} onClick={submit}>Submit for approval</Button>
        <Text size="xs" c="dimmed" ta="center">The office will check the order, may adjust it, and confirm.</Text>
      </Stack>
    </Shell>
  )
}

export function FieldMine() {
  const nav = useNavigate(); const { money, companyId, tick } = useApp(); const [rows, setRows] = useState<any[]>([])
  useEffect(() => { api('/requests').then(setRows) }, [companyId, tick])
  return (
    <Shell title="My orders" back="/">
      <Stack gap={8}>
        {rows.map(r => (
          <UnstyledButton key={r.id} onClick={() => nav('/request/' + r.id)}>
            <Card withBorder padding="sm" radius="md">
              <Group justify="space-between" wrap="nowrap"><Text fw={700}>{r.req_no}</Text>{reqBadge(r.status)}</Group>
              <Text size="sm">{r.customer}</Text>
              <Group justify="space-between"><Text size="xs" c="dimmed">{new Date(r.submitted_at).toLocaleDateString()}</Text><Text fw={600}>{money(r.total)}</Text></Group>
              {r.edited && r.status === 'approved' && <Text size="xs" c="orange.8">The office changed this order. Tap to see.</Text>}
              {r.status === 'rejected' && r.review_note && <Text size="xs" c="red">{r.review_note}</Text>}
            </Card>
          </UnstyledButton>
        ))}
        {!rows.length && <Text c="dimmed" ta="center" mt="xl">No orders yet.</Text>}
      </Stack>
    </Shell>
  )
}

export function FieldRequest() {
  const { id } = useParams(); const { money, tick } = useApp(); const [r, setR] = useState<any>(null)
  useEffect(() => { api(`/requests/${id}`).then(setR) }, [id, tick])
  if (!r) return null
  return (
    <Shell title={r.req_no} back="/mine">
      <Group justify="space-between" mb="xs"><Text fw={700}>{r.customer}</Text>{reqBadge(r.status)}</Group>
      {r.sales_order_no && <Text size="sm" mb="xs">Confirmed as sales order <b>{r.sales_order_no}</b></Text>}
      {r.review_note && <Alert color={r.status === 'rejected' ? 'red' : 'teal'} mb="sm" title="From the office">{r.review_note}</Alert>}
      <Stack gap={6}>
        {r.lines.map((l: any) => {
          const changed = l.submitted_qty == null || Number(l.submitted_qty) !== Number(l.qty) || Number(l.submitted_price) !== Number(l.unit_price)
          return (
            <Paper key={l.id} withBorder p="sm" radius="md" bg={changed ? 'var(--mantine-color-orange-light)' : undefined}>
              <Text fw={600} size="sm">{l.description}</Text>
              <Group justify="space-between"><Text size="sm">{fq(l.qty)} {l.uom} × {money(l.unit_price)}</Text><Text fw={600}>{money(l.amount)}</Text></Group>
              {changed && <Text size="xs" c="orange.8">{l.submitted_qty == null ? 'Added by the office' : `You asked for ${fq(l.submitted_qty)} × ${money(l.submitted_price)}`}</Text>}
            </Paper>)
        })}
      </Stack>
      <Group justify="space-between" mt="md"><Text>Total</Text><Text size="xl" fw={700}>{money(r.total)}</Text></Group>
    </Shell>
  )
}
