import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ActionIcon, Alert, Button, Grid, Group, NumberInput, Paper, Select, Table, Text, TextInput, Title, Badge, Stack, Checkbox } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { IconBarcode, IconPlus, IconTrash, IconAlertTriangle } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, DOC_NAMES, CUSTOMER_DOCS, SUPPLIER_DOCS, today, fmtDate, qty as fq } from '../app-context'
import { AccountSelect, CustomerSelect, ItemSelect, SupplierSelect, isBankOrCash } from '../components/Pickers'
import { LocationSelect, stockAt, useLocations } from '../components/Locations'

interface L { key: number; item_id: number | null; item?: any; description: string; qty: number; uom: string | null; uom_rate: number; unit_price: number; discount: number; account_id: number | null; debit: number; credit: number }
let K = 1
const blank = (): L => ({ key: K++, item_id: null, description: '', qty: 1, uom: null, uom_rate: 1, unit_price: 0, discount: 0, account_id: null, debit: 0, credit: 0 })
const ITEM_DOCS = ['QT', 'SO', 'DO', 'IV', 'CS', 'CN', 'DN', 'PO', 'GR', 'PI', 'AJ', 'ST']
const MONEY_DOCS = ['OR', 'PV']
// documents that move goods, and what their stock location means
const PLACE_LABEL: Record<string, string> = { DO: 'Goods from', IV: 'Goods from', CS: 'Goods from', CN: 'Goods back into', GR: 'Goods into', PI: 'Goods into', AJ: 'Location', ST: 'Move from' }

export default function DocForm() {
  const params = useParams(); const nav = useNavigate(); const { money, me, companyId, company } = useApp()
  const batch = company?.posting_method === 'batch'   // company set up for 'review before posting'
  const [type, setType] = useState(params.type || '')
  const [docId] = useState<number | null>(params.id ? Number(params.id) : null)
  const [h, setH] = useState<any>({ doc_date: today(), customer_id: null, supplier_id: null, bank_account_id: null, to_account_id: null, location_id: null, to_location_id: null, description: '', reference: '', total: 0 })
  const [party, setParty] = useState<any>(null)
  const [lines, setLines] = useState<L[]>([blank()])
  const [open, setOpen] = useState<any[]>([]); const [alloc, setAlloc] = useState<Record<number, number>>({})
  const [busy, setBusy] = useState(false); const [scan, setScan] = useState(''); const scanRef = useRef<HTMLInputElement>(null)
  const isCust = CUSTOMER_DOCS.includes(type), isSupp = SUPPLIER_DOCS.includes(type)
  const seesCost = me!.sees_cost
  const locs = useLocations(); const isST = type === 'ST'
  const moved = /^(DO|GR)-/.test(h.source_no || '')                             // made from a delivery or receipt: the goods have already moved
  const choosePlace = !!PLACE_LABEL[type] && !moved && (locs.many || isST)
  const place: number | null = h.location_id ?? locs.def?.id ?? null
  const inStock = (it: any) => choosePlace && locs.many ? stockAt(it, place) : Number(it.qty_on_hand)

  useEffect(() => {
    if (!docId) return
    api(`/documents/${docId}`).then(async d => {
      setType(d.doc_type)
      setH({ ...d, doc_date: d.doc_date })
      const party = d.customer_id ? await api(`/customers/${d.customer_id}`).catch(() => ({ id: d.customer_id, name: d.customer_name, code: d.customer_code }))
        : d.supplier_id ? (await api(`/suppliers?q=${encodeURIComponent(d.supplier_code)}`))[0] : null
      setParty(party)
      const items = await Promise.all(d.lines.map((l: any) => l.item_id ? api(`/items/${l.item_id}`) : null))
      setLines(d.lines.length ? d.lines.map((l: any, i: number) => ({ ...l, key: K++, qty: Number(l.qty), unit_price: Number(l.unit_price), uom_rate: Number(l.uom_rate), discount: Number(l.discount), debit: Number(l.debit), credit: Number(l.credit),
        item: items[i] })) : [blank()])
    })
  }, [docId])

  // opened from an invoice (?for=<invoice id>): fill everything in, that invoice first
  const forId = Number(new URLSearchParams(window.location.search).get('for')) || null
  const [priority, setPriority] = useState<number | null>(null)
  useEffect(() => {
    if (!forId || docId || !MONEY_DOCS.includes(type)) return
    api(`/payment-defaults/${forId}`).then(async x => {
      const party = x.party === 'customer' ? await api(`/customers/${x.party_id}`) : (await api(`/suppliers?q=${encodeURIComponent(x.party_code)}`))[0]
      setParty(party); setPriority(x.invoice.id)
      setH((v: any) => ({ ...v, [x.party === 'customer' ? 'customer_id' : 'supplier_id']: x.party_id, bank_account_id: x.bank_account_id,
        total: Number(x.invoice.outstanding), description: x.description }))
    })
  }, [forId])

  // receipts / payments: load the party's open invoices
  useEffect(() => {
    const pid = h.customer_id || h.supplier_id
    if (!MONEY_DOCS.includes(type) || !pid) { setOpen([]); return }
    api(`/open-items?party=${type === 'OR' ? 'customer' : 'supplier'}&party_id=${pid}`).then(setOpen)
    setAlloc({})
  }, [h.customer_id, h.supplier_id, type])

  // when filled in from an invoice, changing the amount re-matches: that invoice first, then the oldest others
  useEffect(() => {
    if (!priority || !open.length) return
    let left = Number(h.total || 0); const a: Record<number, number> = {}
    const order = [...open.filter(o => o.id === priority), ...open.filter(o => o.id !== priority)]
    for (const d of order) { if (left <= 0) break; const amt = Math.min(Number(d.outstanding), left); a[d.id] = Math.round(amt * 100) / 100; left -= amt }
    setAlloc(a)
  }, [priority, open, h.total])

  useEffect(() => { if (type === 'CS' && !h.bank_account_id) api('/accounts').then((a: any[]) => setH((x: any) => ({ ...x, bank_account_id: a.find(r => r.special === 'CASH')?.id ?? null }))) }, [type])

  // opened from an item's page (?item=<id>)
  const forItem = Number(new URLSearchParams(window.location.search).get('item')) || null
  useEffect(() => { if (forItem && !docId && companyId !== 'ALL' && ITEM_DOCS.includes(type)) pickItem(lines[0].key, forItem) }, [forItem])

  if (companyId === 'ALL') return <Alert>Choose one company at the top first.</Alert>
  if (isST && locs.loaded && !locs.many && !docId) return <Alert title="You have only one stock location">Add another place first, such as a shop or a van. Then you can move goods between them.
    <Group mt="sm"><Button size="xs" onClick={() => nav('/locations')}>Stock locations</Button></Group></Alert>

  const setLine = (key: number, patch: Partial<L>) => setLines(ls => ls.map(l => l.key === key ? { ...l, ...patch } : l))
  const pickItem = async (key: number, id: number | null) => {
    if (!id) return setLine(key, { item_id: null, item: null })
    const it = await api(`/items/${id}`)
    const base = (it.uoms || []).find((u: any) => Number(u.rate) === 1)
    const price = ['AJ', 'ST'].includes(type) ? 0 : ['PO', 'GR', 'PI'].includes(type) ? Number(it.avg_cost || 0) : Number(base?.price ?? it.sell_price ?? 0)
    setLine(key, { item_id: id, item: it, description: it.description, uom: it.base_uom, uom_rate: 1, unit_price: Math.round(price * 10000) / 10000 })
  }
  const pickUom = (l: L, uom: string | null) => {
    const u = l.item?.uoms?.find((x: any) => x.uom === uom)
    if (!u) return
    const price = isST ? 0 : ['PO', 'GR', 'PI'].includes(type) ? Number(l.item.avg_cost || 0) * Number(u.rate) : Number(u.price || 0)
    setLine(l.key, { uom, uom_rate: Number(u.rate), unit_price: Math.round(price * 10000) / 10000 })
  }
  const onScan = async (e: any) => {
    e.preventDefault(); if (!scan.trim()) return
    try {
      const r = await api(`/items/barcode/${encodeURIComponent(scan.trim())}`, { quiet: true })
      const it = await api(`/items/${r.id}`); const u = it.uoms.find((x: any) => x.uom === r.uom)
      setLines(ls => {
        const same = ls.find(l => l.item_id === r.id && l.uom === r.uom)
        if (same) return ls.map(l => l === same ? { ...l, qty: l.qty + 1 } : l)
        const nl = { ...blank(), item_id: r.id, item: it, description: it.description, uom: r.uom, uom_rate: Number(r.rate), unit_price: isST ? 0 : Number(u?.price ?? it.sell_price) }
        return [...ls.filter(l => l.item_id || l.description), nl]
      })
    } catch { ok(`No item with barcode ${scan}`) }
    setScan(''); scanRef.current?.focus()
  }

  const amount = (l: L) => Math.round((l.qty * l.unit_price - l.discount) * 100) / 100
  const total = ['JE'].includes(type) ? lines.reduce((s, l) => s + (l.debit || 0), 0) : MONEY_DOCS.includes(type) || type === 'TR' ? Number(h.total || 0) : lines.reduce((s, l) => s + amount(l), 0)
  const jeDr = lines.reduce((s, l) => s + (l.debit || 0), 0), jeCr = lines.reduce((s, l) => s + (l.credit || 0), 0)
  const allocated = Object.values(alloc).reduce((s, v) => s + (v || 0), 0)

  const autoMatch = () => {
    let left = Number(h.total || 0); const a: Record<number, number> = {}
    for (const d of open) { if (left <= 0) break; const amt = Math.min(Number(d.outstanding), left); a[d.id] = Math.round(amt * 100) / 100; left -= amt }
    setAlloc(a)
  }

  const save = async (post: boolean) => {
    setBusy(true)
    try {
      const body = { doc_type: type, ...h, doc_date: typeof h.doc_date === 'string' ? h.doc_date.slice(0, 10) : h.doc_date, location_id: choosePlace ? place : null, total, post,
        lines: lines.filter(l => l.item_id || l.description || l.account_id).map(l => ({ ...l, item: undefined })),
        allocations: Object.entries(alloc).filter(([, v]) => v > 0).map(([k, v]) => ({ to_doc_id: Number(k), amount: v })) }
      const r = docId ? await api(`/documents/${docId}`, { method: 'PUT', body }) : await api('/documents', { body })
      ok(`${DOC_NAMES[type]} ${r.doc_no} ${post ? 'posted' : 'saved as draft'}`)
      nav('/doc/' + r.id, { replace: true })
    } catch { /* shown */ } finally { setBusy(false) }
  }

  const overLimit = party && isCust && Number(party.credit_limit) > 0 && Number(party.balance) + total > Number(party.credit_limit)
  const lowStock = lines.filter(l => l.item && (['IV', 'CS', 'DO', 'SO', 'ST'].includes(type)) && !moved && l.qty * l.uom_rate > inStock(l.item))
  const placeName = locs.active.find(l => l.id === place)?.name

  return (
    <>
      <Group justify="space-between" mb="md">
        <Title order={2}>{docId ? `Edit ${DOC_NAMES[type]?.toLowerCase()} ${h.doc_no || ''}` : `New ${DOC_NAMES[type]?.toLowerCase()}`}</Title>
        {h.source_no && <Badge size="lg" variant="light">From {h.source_no}</Badge>}
      </Group>
      <Paper withBorder radius="md" p="md" mb="md">
        <Grid>
          {isCust && type !== 'CS' && <Grid.Col span={{ base: 12, md: 5 }}>
            <CustomerSelect label="Customer" required disabled={!!priority} value={h.customer_id} initial={party} onChange={(id, row) => { setH({ ...h, customer_id: id }); setParty(row) }} />
            {party && <Text size="xs" c="dimmed" mt={4}>Owes {money(party.balance)}{Number(party.credit_limit) > 0 ? ` · credit limit ${money(party.credit_limit)}` : ''}</Text>}
          </Grid.Col>}
          {type === 'CS' && <Grid.Col span={{ base: 12, md: 5 }}><CustomerSelect label="Customer (optional, walk-in if empty)" value={h.customer_id} initial={party} onChange={(id, row) => { setH({ ...h, customer_id: id }); setParty(row) }} /></Grid.Col>}
          {isSupp && <Grid.Col span={{ base: 12, md: 5 }}><SupplierSelect label="Supplier" required disabled={!!priority} value={h.supplier_id} initial={party} onChange={(id, row) => { setH({ ...h, supplier_id: id }); setParty(row) }} />
            {party && <Text size="xs" c="dimmed" mt={4}>We owe {money(-Number(party.balance || 0))}</Text>}</Grid.Col>}
          {['OR', 'PV', 'CS', 'TR'].includes(type) && <Grid.Col span={{ base: 12, md: 4 }}>
            <AccountSelect label={type === 'TR' ? 'From account' : type === 'PV' ? 'Pay from' : 'Paid into'} required accountFilter={isBankOrCash} value={h.bank_account_id} onChange={id => setH({ ...h, bank_account_id: id })} /></Grid.Col>}
          {type === 'TR' && <Grid.Col span={{ base: 12, md: 4 }}><AccountSelect label="To account" required accountFilter={isBankOrCash} value={h.to_account_id} onChange={id => setH({ ...h, to_account_id: id })} /></Grid.Col>}
          {choosePlace && <Grid.Col span={{ base: 12, md: isST ? 3 : 2 }}><LocationSelect label={PLACE_LABEL[type]} required list={locs.active} value={place} onChange={id => setH({ ...h, location_id: id })} /></Grid.Col>}
          {isST && <Grid.Col span={{ base: 12, md: 3 }}><LocationSelect label="Move to" required list={locs.active.filter(l => l.id !== place)} value={h.to_location_id === place ? null : h.to_location_id} onChange={id => setH({ ...h, to_location_id: id })} /></Grid.Col>}
          <Grid.Col span={{ base: 6, md: 2 }}><DateInput label="Date" required valueFormat="DD MMM YYYY" value={h.doc_date ? new Date(h.doc_date) : null}
            onChange={d => setH({ ...h, doc_date: d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : today() })} /></Grid.Col>
          {[...MONEY_DOCS, 'TR'].includes(type) && <Grid.Col span={{ base: 6, md: 2 }}><NumberInput label="Amount" required min={0} decimalScale={2} thousandSeparator value={h.total} onChange={v => setH({ ...h, total: Number(v) || 0 })} /></Grid.Col>}
          <Grid.Col span={{ base: 6, md: 3 }}><TextInput label={MONEY_DOCS.includes(type) ? 'Cheque / bank ref' : 'Reference'} value={h.reference || ''} onChange={e => setH({ ...h, reference: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}><TextInput label="Description / note" value={h.description || ''} onChange={e => setH({ ...h, description: e.currentTarget.value })} /></Grid.Col>
        </Grid>
        {overLimit && <Alert mt="sm" color="orange" icon={<IconAlertTriangle size={18} />}>This takes {party.name} over their credit limit of {money(party.credit_limit)}.</Alert>}
      </Paper>

      {ITEM_DOCS.includes(type) && (
        <Paper withBorder radius="md" p="md" mb="md">
          <Group justify="space-between" mb="xs">
            <Text fw={600}>{type === 'AJ' ? 'Items to adjust (use a minus quantity to remove stock)' : isST ? 'Items to move' : 'Items'}</Text>
            {type !== 'AJ' && <form onSubmit={onScan}><TextInput ref={scanRef} size="xs" w={240} leftSection={<IconBarcode size={16} />} placeholder="Scan or type barcode, press Enter" value={scan} onChange={e => setScan(e.currentTarget.value)} /></form>}
          </Group>
          <Table className="doc-lines" verticalSpacing={6}>
            <Table.Thead><Table.Tr><Table.Th w="38%">Item</Table.Th><Table.Th w={110}>Unit</Table.Th><Table.Th w={110} className="num">Qty</Table.Th>
              {!isST && <Table.Th w={130} className="num">{type === 'AJ' ? 'Unit cost (in only)' : 'Unit price'}</Table.Th>}{type !== 'AJ' && !isST && <Table.Th w={110} className="num">Discount</Table.Th>}
              {type !== 'AJ' && !isST && <Table.Th className="num">Amount</Table.Th>}<Table.Th w={40} /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {lines.map(l => (
                <Table.Tr key={l.key}>
                  <Table.Td>
                    <ItemSelect value={l.item_id} initial={l.item} onChange={id => pickItem(l.key, id)} size="sm" />
                    {l.item && <Text size="xs" c="dimmed" mt={2}>{choosePlace && locs.many ? `${fq(inStock(l.item))} at ${placeName} · ${fq(l.item.qty_on_hand)} in all` : `In stock ${fq(l.item.qty_on_hand)}`} {l.item.base_uom}{seesCost && !isST && l.item.avg_cost != null ? ` · avg cost ${money(l.item.avg_cost)}` : ''}</Text>}
                    {!l.item_id && ['PI', 'DN'].includes(type) && <Group gap={6} mt={4} grow>
                      <TextInput size="xs" placeholder="Or describe a service / expense" value={l.description} onChange={e => setLine(l.key, { description: e.currentTarget.value })} />
                      <AccountSelect size="xs" placeholder="Account" value={l.account_id} onChange={id => setLine(l.key, { account_id: id })} /></Group>}
                  </Table.Td>
                  <Table.Td><Select size="sm" searchable selectFirstOptionOnChange allowDeselect={false} nothingFoundMessage="No match" comboboxProps={{ width: 200 }} data={(l.item?.uoms || []).map((u: any) => ({ value: u.uom, label: Number(u.rate) === 1 ? u.uom : `${u.uom} (${Number(u.rate)} ${l.item.base_uom})` }))} value={l.uom} onChange={v => pickUom(l, v)} disabled={!l.item} /></Table.Td>
                  <Table.Td><NumberInput size="sm" value={l.qty} onChange={v => setLine(l.key, { qty: Number(v) || 0 })} decimalScale={4} hideControls styles={{ input: { textAlign: 'right' } }} /></Table.Td>
                  {!isST && <Table.Td><NumberInput size="sm" value={l.unit_price} onChange={v => setLine(l.key, { unit_price: Number(v) || 0 })} decimalScale={4} min={0} hideControls thousandSeparator styles={{ input: { textAlign: 'right' } }} /></Table.Td>}
                  {type !== 'AJ' && !isST && <Table.Td><NumberInput size="sm" value={l.discount} onChange={v => setLine(l.key, { discount: Number(v) || 0 })} decimalScale={2} min={0} hideControls styles={{ input: { textAlign: 'right' } }} /></Table.Td>}
                  {type !== 'AJ' && !isST && <Table.Td className="num" fw={600}>{money(amount(l))}</Table.Td>}
                  <Table.Td><ActionIcon variant="subtle" color="gray" aria-label="Remove line" onClick={() => setLines(ls => ls.length > 1 ? ls.filter(x => x.key !== l.key) : [blank()])}><IconTrash size={16} /></ActionIcon></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          <Group justify="space-between" mt="sm">
            <Button variant="light" size="xs" leftSection={<IconPlus size={14} />} onClick={() => setLines(ls => [...ls, blank()])}>Add line</Button>
            {type !== 'AJ' && !isST && <Text size="lg" fw={700}>Total {money(total)}</Text>}
          </Group>
          {lowStock.length > 0 && <Alert mt="sm" color="orange" icon={<IconAlertTriangle size={18} />}>Not enough stock{choosePlace && locs.many ? ` at ${placeName}` : ''} for {lowStock.map(l => l.item.code).join(', ')}. {isST ? 'A transfer can only move what is there.' : 'You can still save; stock will go negative.'}</Alert>}
        </Paper>
      )}

      {type === 'JE' && (
        <Paper withBorder radius="md" p="md" mb="md">
          <Table className="doc-lines"><Table.Thead><Table.Tr><Table.Th w="40%">Account</Table.Th><Table.Th>Description</Table.Th><Table.Th w={150} className="num">Debit</Table.Th><Table.Th w={150} className="num">Credit</Table.Th><Table.Th w={40} /></Table.Tr></Table.Thead>
            <Table.Tbody>{lines.map(l => (
              <Table.Tr key={l.key}>
                <Table.Td><AccountSelect size="sm" value={l.account_id} onChange={id => setLine(l.key, { account_id: id })} /></Table.Td>
                <Table.Td><TextInput size="sm" value={l.description} onChange={e => setLine(l.key, { description: e.currentTarget.value })} /></Table.Td>
                <Table.Td><NumberInput size="sm" value={l.debit || ''} onChange={v => setLine(l.key, { debit: Number(v) || 0, credit: 0 })} decimalScale={2} min={0} hideControls thousandSeparator styles={{ input: { textAlign: 'right' } }} /></Table.Td>
                <Table.Td><NumberInput size="sm" value={l.credit || ''} onChange={v => setLine(l.key, { credit: Number(v) || 0, debit: 0 })} decimalScale={2} min={0} hideControls thousandSeparator styles={{ input: { textAlign: 'right' } }} /></Table.Td>
                <Table.Td><ActionIcon variant="subtle" color="gray" aria-label="Remove line" onClick={() => setLines(ls => ls.length > 1 ? ls.filter(x => x.key !== l.key) : [blank()])}><IconTrash size={16} /></ActionIcon></Table.Td>
              </Table.Tr>))}
            </Table.Tbody>
            <Table.Tfoot><Table.Tr><Table.Td /><Table.Td fw={600}>Totals</Table.Td><Table.Td className="num" fw={700}>{money(jeDr)}</Table.Td><Table.Td className="num" fw={700}>{money(jeCr)}</Table.Td><Table.Td /></Table.Tr></Table.Tfoot>
          </Table>
          <Group justify="space-between" mt="sm">
            <Button variant="light" size="xs" leftSection={<IconPlus size={14} />} onClick={() => setLines(ls => [...ls, blank()])}>Add line</Button>
            {Math.abs(jeDr - jeCr) > 0.001 ? <Badge color="red" size="lg" variant="light">Out by {money(jeDr - jeCr)}</Badge> : jeDr > 0 && <Badge color="teal" size="lg" variant="light">Balanced</Badge>}
          </Group>
        </Paper>
      )}

      {MONEY_DOCS.includes(type) && (h.customer_id || h.supplier_id) && (
        <Paper withBorder radius="md" p="md" mb="md">
          <Group justify="space-between" mb="xs">
            <Text fw={600}>Match to unpaid {type === 'OR' ? 'invoices' : 'purchase invoices'}</Text>
            <Button size="xs" variant="light" onClick={autoMatch} disabled={!h.total}>Match oldest first</Button>
          </Group>
          {open.length ? <Table>
            <Table.Thead><Table.Tr><Table.Th>Document</Table.Th><Table.Th>Date</Table.Th><Table.Th className="num">Days</Table.Th><Table.Th className="num">Outstanding</Table.Th><Table.Th w={160} className="num">Pay now</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{open.map(d => (
              <Table.Tr key={d.id}><Table.Td>{d.doc_no}</Table.Td><Table.Td>{fmtDate(d.doc_date)}</Table.Td><Table.Td className="num">{d.days}</Table.Td><Table.Td className="num">{money(d.outstanding)}</Table.Td>
                <Table.Td><NumberInput size="xs" min={0} max={Number(d.outstanding)} decimalScale={2} hideControls value={alloc[d.id] || ''} onChange={v => setAlloc({ ...alloc, [d.id]: Number(v) || 0 })} styles={{ input: { textAlign: 'right' } }} /></Table.Td></Table.Tr>))}
            </Table.Tbody></Table> : <Text c="dimmed" size="sm">No unpaid documents entered in MSB Ledger. The amount will reduce their opening balance.</Text>}
          {allocated > Number(h.total || 0) + 0.001 && <Alert color="red" mt="sm">Matched {money(allocated)} is more than the amount received.</Alert>}
          {allocated > 0 && allocated < Number(h.total || 0) && <Text size="sm" c="dimmed" mt="xs">{money(Number(h.total) - allocated)} will stay unmatched (on account).</Text>}
        </Paper>
      )}

      <Group justify="flex-end" className="no-print">
        <Button variant="default" onClick={() => nav(-1)}>Back</Button>
        {batch ? <>
          <Button variant="light" loading={busy} onClick={() => save(true)} disabled={(type === 'JE' && Math.abs(jeDr - jeCr) > 0.001) || (isST && !h.to_location_id)}>
            {['QT', 'SO', 'PO'].includes(type) ? 'Save & confirm now' : 'Post now'}</Button>
          <Button loading={busy} disabled={isST && !h.to_location_id} onClick={() => save(false)}>Save for review</Button></> : <>
          <Button variant="light" loading={busy} disabled={isST && !h.to_location_id} onClick={() => save(false)}>Save draft</Button>
          <Button loading={busy} onClick={() => save(true)} disabled={(type === 'JE' && Math.abs(jeDr - jeCr) > 0.001) || (isST && !h.to_location_id)}>
            {['QT', 'SO', 'PO'].includes(type) ? 'Save & confirm' : 'Save & post'}</Button></>}
      </Group>
    </>
  )
}
