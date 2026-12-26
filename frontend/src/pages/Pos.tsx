import { useEffect, useMemo, useRef, useState } from 'react'
import { ActionIcon, Badge, Button, Drawer, Group, Kbd, Modal, NumberInput, ScrollArea, SimpleGrid, Stack, Table, Text, TextInput, UnstyledButton } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import {
  IconBarcode, IconLogout, IconShieldLock, IconReceipt, IconPrinter, IconX, IconCashRegister, IconArrowBigDownLines, IconArrowBigUpLines,
  IconLock, IconListSearch, IconTag, IconHistory, IconPlayerPause, IconPlayerPlay, IconTrash, IconHome, IconLayoutGrid, IconUser,
  IconHandFinger, IconKeyboard, IconMinus, IconPlus,
} from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp, qty as fq } from '../app-context'
import { CustomerSelect } from '../components/Pickers'
import ThemeToggle from '../components/ThemeToggle'
import { TwoStepModal } from '../components/TwoStep'
import { OpenCounter, CashMove, CloseCounter, ZReport } from '../components/PosShift'
import NumPad from '../components/NumPad'
import { stockAt } from '../components/Locations'
import { useTouchMode } from '../components/touch'

interface Line { key: number; item: any; uom: string; rate: number; price: number; listPrice: number; qty: number; discount: number }
interface Pay { paytype: any; amount: number; reference: string }
let K = 1
const r2 = (n: number) => Math.round(n * 100) / 100
const quickCash = (t: number) => [...new Set([5, 10, 50, 100].map(n => Math.ceil((t + 0.001) / n) * n))].filter(v => v > t).slice(0, 3)
const HOLD_KEY = 'msb.pos.held'

export default function Pos() {
  const [mfaOpen, setMfaOpen] = useState(false)
  const { me, money, companyId, setCompanyId, logout, tick } = useApp()
  const posCompany = me!.companies.find(c => c.id === me!.pos_company_id)
  useEffect(() => { if (posCompany && companyId !== String(posCompany.id)) setCompanyId(String(posCompany.id)) }, [posCompany?.id, companyId])
  const ready = !!posCompany && companyId === String(posCompany.id)
  const sup = me!.user.role !== 'cashier'   // supervisors may change price and give discounts

  const [view, setView] = useState<'menu' | 'till'>('menu')
  const [shift, setShift] = useState<any>(undefined); const [defaultFloat, setDefaultFloat] = useState(100)
  const [allItems, setItems] = useState<any[]>([]); const [places, setPlaces] = useState<any[]>([])
  // with several stock locations the till shows what is at its own place, not the company's total
  const at = (it: any) => places.length > 1 && shift?.location_id ? { ...it, qty_on_hand: stockAt(it, shift.location_id) } : it
  const items = useMemo(() => allItems.map(at), [allItems, places, shift?.location_id])
  const [paytypes, setPaytypes] = useState<any[]>([])
  const [lines, setLines] = useState<Line[]>([]); const [sel, setSel] = useState<number | null>(null)
  const [customer, setCustomer] = useState<any>(null)
  const [touchMode, setTouchMode] = useTouchMode()
  const [q, setQ] = useState(''); const scanRef = useRef<HTMLInputElement>(null)
  const qRef = useRef(''); qRef.current = q
  const focusScan = () => setTimeout(() => {
    if (touchMode) { const a = document.activeElement as HTMLElement | null; if (a?.tagName === 'INPUT') a.blur() }
    else scanRef.current?.focus()
  }, 60)
  const [tileGroup, setTileGroup] = useState<string | null>(null)
  // dialogs
  const [opening, setOpening] = useState(false); const [closing, setClosing] = useState(false); const [z, setZ] = useState<any>(null)
  const [cashMove, setCashMove] = useState<'in' | 'out' | null>(null); const [paying, setPaying] = useState(false)
  const [receipt, setReceipt] = useState<any>(null); const [bills, setBills] = useState<any>(null)
  const [touch, setTouch] = useState(false); const [checker, setChecker] = useState(false); const [custOpen, setCustOpen] = useState(false)
  const [ask, setAsk] = useState<null | { title: string; value: number; apply: (v: number) => void }>(null)
  const [held, setHeld] = useState<any[]>(() => JSON.parse(localStorage.getItem(HOLD_KEY) || '[]'))
  const [resumeOpen, setResumeOpen] = useState(false)
  const [clock, setClock] = useState(new Date())
  useEffect(() => { const t = setInterval(() => setClock(new Date()), 30000); return () => clearInterval(t) }, [])
  useEffect(() => { localStorage.setItem(HOLD_KEY, JSON.stringify(held)) }, [held])

  const loadShift = () => api('/pos/shift', { quiet: true }).then(r => { setShift(r.shift); setDefaultFloat(Number(r.default_float)); setPlaces(r.locations || []) }).catch(() => setShift(null))
  const loadItems = () => api('/items?q=').then(setItems)
  useEffect(() => { if (!ready) return; loadItems(); loadShift(); api('/pos/paytypes').then(setPaytypes) }, [ready])
  useEffect(() => { if (ready && tick) { loadItems(); loadShift() } }, [tick])     // stock and counter totals stay current

  const unitsOf = (it: any) => { const u = (it.uoms || []).filter((x: any) => Number(x.price) > 0); return u.length ? u : [{ uom: it.base_uom, rate: 1, price: it.sell_price }] }
  const current = lines.find(l => l.key === sel) || null
  const total = r2(lines.reduce((s, l) => s + l.qty * l.price - l.discount, 0))
  const count = lines.reduce((s, l) => s + l.qty, 0)

  const add = (it: any, uom?: string, n = 1) => {
    const units = unitsOf(it); const u = units.find((x: any) => x.uom === uom) || units[0]
    if (!(Number(u.price) > 0)) { ok(`${it.code} has no selling price yet. Ask the office to set one.`); return }
    setLines(ls => {
      const ex = ls.find(l => l.item.id === it.id && l.uom === u.uom && !l.discount)
      if (ex) { setSel(ex.key); return ls.map(l => l === ex ? { ...l, qty: l.qty + n } : l) }
      const nl = { key: K++, item: it, uom: u.uom, rate: Number(u.rate), price: Number(u.price), listPrice: Number(u.price), qty: n, discount: 0 }
      setSel(nl.key); return [...ls, nl]
    })
  }
  const upd = (patch: Partial<Line> | ((l: Line) => Partial<Line>)) => {
    if (!current) return ok('Select a line first.')
    setLines(ls => ls.map(l => l.key === current.key ? { ...l, ...(typeof patch === 'function' ? patch(l) : patch) } : l))
  }
  const remove = () => { if (!current) return; setLines(ls => ls.filter(l => l.key !== current.key)); setSel(null) }
  const needSup = (what: string) => { if (!sup) { ok(`${what} needs a supervisor (counter sales or owner).`); return true } return false }

  // Each scan is taken out of the box the moment Enter is pressed and looked up in order, so a second scan that
  // arrives while the first is still being looked up can never be glued onto the end of the first code.
  const scanQueue = useRef(Promise.resolve())
  const scan = (typed?: string) => {
    const code = (typed ?? q).trim(); if (!code) { if (lines.length) setPaying(true); return }
    setQ('')
    scanQueue.current = scanQueue.current.then(() => lookup(code)).catch(() => {})
  }
  const lookup = async (code: string) => {
    const m = code.match(/^(\d+(?:\.\d+)?)\*(.+)$/)   // "5*SB1013" = quantity 5 of SB1013
    const n = m ? Number(m[1]) : 1, key = m ? m[2] : code
    if (!(n > 0) || n > 9999) { ok(`Quantity ${m?.[1]} is not allowed. Use 1 to 9999.`); focusScan(); return }
    try {
      const r = await api(`/items/barcode/${encodeURIComponent(key)}`, { quiet: true })
      const it = items.find(i => i.id === r.id) || at(await api(`/items/${r.id}`))
      add(it, r.uom, n)
    } catch {
      const hits = items.filter(i => i.code.toLowerCase().includes(key.toLowerCase()) || i.description.toLowerCase().includes(key.toLowerCase()))
      if (hits.length === 1) add(hits[0], undefined, n)
      else { setQ(prev => prev || code); setTouch(true) }      // not found: put it back so it can be searched
    }
    focusScan()
  }

  const hold = () => {
    if (!lines.length) return ok('Nothing to hold.')
    const no = (held.reduce((m, h) => Math.max(m, h.no), 0) || 0) + 1
    setHeld([...held, { no, at: new Date().toISOString(), lines, customer, total }]); setLines([]); setCustomer(null); setSel(null)
    ok(`Bill held as #${no}`); focusScan()
  }
  const resume = (h: any) => {
    if (lines.length) return ok('Finish or hold the current bill first.')
    setLines(h.lines.map((l: Line) => ({ ...l, key: K++ }))); setCustomer(h.customer); setHeld(held.filter(x => x.no !== h.no)); setResumeOpen(false); focusScan()
  }
  const lastReceipt = async () => {
    const t = await api('/pos/today'); const s = t.sales.find((x: any) => x.status === 'posted')
    if (!s) return ok('No bills yet in this counter session.')
    setReceipt(await api(`/pos/receipt/${s.id}`))
  }
  const openBills = async () => setBills(await api('/pos/today'))
  const voidBill = async (s: any) => {
    if (!window.confirm(`Void ${s.doc_no} for ${money(s.total)}? Stock and money go back.`)) return
    await api(`/pos/void/${s.id}`, { method: 'POST' }); ok(`${s.doc_no} voided`); openBills(); loadShift(); loadItems()
  }

  // keyboard (SQL-POS style): F2 products, F4 hold, F6 last receipt, F8 price, F9 discount, F10 pay, +/- qty, Del line
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (view !== 'till' || paying || receipt || closing || ask || bills || touch || checker || resumeOpen || custOpen || cashMove) {
        if (receipt && (e.key === 'Enter' || e.key === 'Escape')) { e.preventDefault(); setReceipt(null); focusScan() }
        return
      }
      const map: Record<string, () => void> = {
        F2: () => setTouch(true), F4: hold, F6: lastReceipt, F10: () => lines.length && setPaying(true),
        F8: () => !needSup('Changing price') && current && setAsk({ title: 'New unit price', value: current.price, apply: v => upd({ price: v }) }),
        F9: () => !needSup('A discount') && current && setAsk({ title: 'Discount amount for this line', value: current.discount, apply: v => upd({ discount: v }) }),
        Delete: remove,
      }
      if (map[e.key]) { e.preventDefault(); map[e.key]() }
      const tag = (document.activeElement as HTMLElement | null)?.tagName
      if (touchMode && tag !== 'INPUT' && tag !== 'TEXTAREA' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        if (e.key === 'Enter') { e.preventDefault(); if (qRef.current) scan(qRef.current) }
        else if (e.key.length === 1) { e.preventDefault(); setQ(v => v + e.key) }
        else if (e.key === 'Backspace') { e.preventDefault(); setQ(v => v.slice(0, -1)) }
      }
      if ((e.key === '+' || e.key === '-') && document.activeElement === scanRef.current && !q) { e.preventDefault(); upd(l => ({ qty: Math.max(1, l.qty + (e.key === '+' ? 1 : -1)) })) }
    }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  })

  if (!ready || shift === undefined) return <div className="pos-root" />

  const top = (
    <div className="pos-top">
      <Group gap="md" wrap="nowrap">
        <Text fw={800} size="lg">MSB POS</Text>
        <Text size="sm" c="gray.3">{posCompany?.name} · Counter C1</Text>
        <Badge color={shift ? 'teal' : 'red'} variant="filled">{shift ? `OPEN · ${shift.shift_no}${places.length > 1 && shift.location ? ' · ' + shift.location : ''}` : "CLOSED"}</Badge>
      </Group>
      <Group gap="md" wrap="nowrap">
        <Button size="xs" variant="subtle" color="gray.3" leftSection={touchMode ? <IconKeyboard size={16} /> : <IconHandFinger size={16} />}
          onClick={() => { setTouchMode(!touchMode); focusScan() }} aria-label={touchMode ? 'Switch to keyboard mode' : 'Switch to touch mode'}>
          {touchMode ? 'Keyboard mode' : 'Touch mode'}</Button>
        <ThemeToggle variant="subtle" />
        <div style={{ textAlign: 'right' }}><Text size="sm" fw={600}>{me!.user.full_name}</Text>
          <Text size="xs" c="gray.4">{clock.toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short' })} {clock.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}</Text></div>
        {view === 'till' && <Button size="xs" variant="light" color="gray" leftSection={<IconHome size={16} />} onClick={() => setView('menu')}>Menu</Button>}
        {!shift && <ActionIcon variant="subtle" color="gray.3" size="lg" onClick={() => setMfaOpen(true)} aria-label="Two-step sign-in"><IconShieldLock /></ActionIcon>}
        <ActionIcon variant="subtle" color="gray.3" size="lg" onClick={logout} aria-label="Sign out"><IconLogout /></ActionIcon>
      </Group>
    </div>
  )

  const dialogs = <>
    <TwoStepModal opened={mfaOpen} onClose={() => setMfaOpen(false)} />
    <OpenCounter places={places} opened={opening} defaultFloat={defaultFloat} onClose={() => setOpening(false)} onOpened={s => { setShift(s); setOpening(false); setView('till'); focusScan() }} />
    <CashMove kind={cashMove} onClose={() => setCashMove(null)} onDone={setShift} />
    <CloseCounter opened={closing} shift={shift} onClose={() => setClosing(false)} onClosed={zz => { setClosing(false); setZ(zz); setShift(null); setView('menu') }} />
    <Modal opened={!!z} onClose={() => setZ(null)} size="sm" centered withCloseButton={false}>
      {z && <><ZReport z={z} /><Group grow mt="md"><Button variant="default" leftSection={<IconPrinter size={18} />} onClick={() => window.print()}>Print</Button><Button onClick={() => setZ(null)}>Done</Button></Group></>}
    </Modal>
    <Receipt r={receipt} onClose={() => { setReceipt(null); focusScan() }} />
    <Drawer opened={!!bills} onClose={() => { setBills(null); focusScan() }} position="right" size="md" title={<Text fw={700}>Bills this counter session</Text>}>
      {bills && <>
        <Text size="sm" mb="sm">{bills.count} bills · {money(bills.grand_total)}</Text>
        <Table fz="sm" verticalSpacing={4}><Table.Tbody>{bills.sales.map((s: any) => (
          <Table.Tr key={s.id} style={s.status === 'cancelled' ? { opacity: 0.5, textDecoration: 'line-through' } : undefined}>
            <Table.Td><Text size="sm" fw={600}>{s.doc_no}</Text><Text size="xs" c="dimmed">{new Date(s.posted_at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })} · {s.items} lines · {s.pay_method}</Text></Table.Td>
            <Table.Td className="num" fw={600}>{money(s.total)}</Table.Td>
            <Table.Td><Group gap={2} justify="flex-end" wrap="nowrap">
              <ActionIcon variant="subtle" onClick={async () => { setBills(null); setReceipt(await api(`/pos/receipt/${s.id}`)) }} aria-label="Reprint"><IconReceipt size={18} /></ActionIcon>
              {s.status === 'posted' && <Button size="compact-xs" variant="subtle" color="red" onClick={() => voidBill(s)}>Void</Button>}
            </Group></Table.Td></Table.Tr>))}</Table.Tbody></Table>
        {!bills.sales.length && <Text c="dimmed">No bills yet.</Text>}
      </>}
    </Drawer>
    <PriceChecker opened={checker} items={items} onClose={() => { setChecker(false); focusScan() }} />
  </>

  // ---------------- home menu (SQL-POS main screen) ----------------
  if (view === 'menu') {
    const tile = (label: string, icon: any, onClick: () => void, opts: { wide?: boolean; color?: string; disabled?: boolean; note?: string } = {}) => (
      <UnstyledButton onClick={onClick} disabled={opts.disabled} className={'pos-menu-tile' + (opts.wide ? ' wide' : '')} style={{ background: opts.color, opacity: opts.disabled ? 0.45 : 1 }}>
        {icon}<Text fw={600} mt={6}>{label}</Text>{opts.note && <Text size="xs" c="dimmed">{opts.note}</Text>}
      </UnstyledButton>)
    return (
      <div className="pos-root">
        {top}
        <div className="pos-menu">
          <div className="pos-menu-grid">
            {tile('POS', <IconCashRegister size={48} stroke={1.3} />, () => shift ? (setView('till'), focusScan()) : setOpening(true),
              { wide: true, color: 'linear-gradient(135deg,#ffd6a5,#fbb1bd)', note: shift ? `Counter open since ${new Date(shift.opened_at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}` : "Sorry, we're CLOSED. Tap to open the counter" })}
            {tile('Cash In', <IconArrowBigDownLines size={36} stroke={1.3} />, () => setCashMove('in'), { disabled: !shift })}
            {tile('Cash Out', <IconArrowBigUpLines size={36} stroke={1.3} />, () => setCashMove('out'), { disabled: !shift })}
            {tile('Close Counter', <IconLock size={36} stroke={1.3} />, () => { loadShift().then(() => setClosing(true)) }, { disabled: !shift })}
            {tile('Print Last Receipt', <IconReceipt size={36} stroke={1.3} />, lastReceipt, { disabled: !shift })}
            {tile('Bills / Void', <IconHistory size={36} stroke={1.3} />, openBills, { disabled: !shift })}
            {tile('Price Checker', <IconTag size={36} stroke={1.3} />, () => setChecker(true))}
            {tile('Held Bills', <IconPlayerPlay size={36} stroke={1.3} />, () => setResumeOpen(true), { note: held.length ? `${held.length} waiting` : 'none' })}
          </div>
          {shift && <Group justify="center" mt="lg" gap="xl">
            <Text size="sm" c="dimmed">Bills {shift.sales} · Sales {money(shift.gross)} · Cash expected in drawer <b>{money(shift.expected_cash)}</b></Text>
          </Group>}
        </div>
        {dialogs}
        <HeldBills opened={resumeOpen} held={held} onClose={() => setResumeOpen(false)} onResume={h => { resume(h); setView('till') }} onDrop={no => setHeld(held.filter(x => x.no !== no))} />
      </div>
    )
  }

  // ---------------- till (SQL-POS grid mode) ----------------
  const fn = (label: string, onClick: () => void, opts: { k?: string; supOnly?: boolean; color?: string } = {}) => (
    <Button size="md" px={6} variant="default" color={opts.color} disabled={opts.supOnly && !sup} onClick={() => { onClick(); focusScan() }} className="pos-fn">
      <Stack gap={0} align="center"><span>{label}</span>{opts.k && <Text size="9px" c="dimmed">{opts.k}</Text>}</Stack>
    </Button>)

  // ---------------- till, touch mode (SQL-POS touch screen): product buttons on screen, bill on the right ----------------
  const groups = [...new Set(items.map(i => i.item_group).filter(Boolean))].sort() as string[]
  const tiles = items.filter(i => (!tileGroup || i.item_group === tileGroup)
    && (!q || (i.code + ' ' + i.description + ' ' + (i.barcode || '')).toLowerCase().includes(q.toLowerCase()))).slice(0, 120)
  const big = (label: string, icon: any, onClick: () => void, opts: { supOnly?: boolean; color?: string; disabled?: boolean } = {}) => (
    <Button h={60} px={4} variant="default" color={opts.color} disabled={opts.disabled || (opts.supOnly && !sup)} onClick={onClick} className="pos-fn"
      styles={{ label: { flexDirection: 'column', gap: 2, lineHeight: 1.1 } }}>{icon}<span>{label}</span></Button>)
  const touchBody = (
      <div className="pos-body touch">
        <div className="pos-left">
          <form onSubmit={e => { e.preventDefault(); scan() }}>
            <Group gap={6} wrap="nowrap">
              <TextInput ref={scanRef} size="lg" style={{ flex: 1 }} leftSection={<IconBarcode />} placeholder="Search products, or scan"
                value={q} onChange={e => setQ(e.currentTarget.value)} rightSection={q ? <ActionIcon size="lg" variant="subtle" onClick={() => setQ('')} aria-label="Clear search"><IconX size={20} /></ActionIcon> : null} />
            </Group>
          </form>
          <ScrollArea type="never" my={8}><Group gap={6} wrap="nowrap">
            <Button size="md" radius="xl" style={{ flexShrink: 0 }} variant={tileGroup ? 'default' : 'filled'} onClick={() => setTileGroup(null)}>All</Button>
            {groups.map(g => <Button key={g} size="md" radius="xl" style={{ flexShrink: 0 }} variant={tileGroup === g ? 'filled' : 'default'} onClick={() => setTileGroup(tileGroup === g ? null : g)}>{g}</Button>)}
          </Group></ScrollArea>
          <div className="pos-tiles">
            <SimpleGrid cols={{ base: 2, sm: 3, lg: 4, xl: 5 }} spacing={8}>
              {tiles.map(it => {
                const u = unitsOf(it)[0]; const noPrice = !(Number(u.price) > 0)
                return <UnstyledButton key={it.id} className="pos-tile" style={noPrice ? { opacity: 0.5 } : undefined} onClick={() => add(it)} aria-label={`Add ${it.description}`}>
                  <Text fw={700} lineClamp={2} lh={1.25}>{it.description}</Text><Text size="xs" c="dimmed">{it.code}</Text>
                  <Group justify="space-between" mt="auto" wrap="nowrap">{noPrice ? <Text size="sm" c="orange.8" fw={600}>No price</Text>
                    : <Text fw={800} size="lg" c="var(--mantine-color-blue-text)">{money(u.price)}<Text span size="xs" c="dimmed" fw={500}> /{u.uom}</Text></Text>}
                    <Badge size="sm" variant="light" color={Number(it.qty_on_hand) <= 0 ? 'red' : 'teal'}>{fq(it.qty_on_hand)}</Badge></Group>
                </UnstyledButton>
              })}
              {!tiles.length && <Text c="dimmed" py="xl">No products match.</Text>}
            </SimpleGrid>
          </div>
          <div className="pos-fnbar touch">
            {big('QTY', <Text fw={800} size="lg">123</Text>, () => current && setAsk({ title: 'Quantity', value: current.qty, apply: v => v > 9999 ? ok('Quantity can be at most 9999.') : upd({ qty: Math.max(0.0001, v) }) }), { disabled: !current })}
            {big('UOM', <IconLayoutGrid size={20} />, () => upd(l => { const us = unitsOf(l.item); const i = us.findIndex((u: any) => u.uom === l.uom); const u = us[(i + 1) % us.length]; return { uom: u.uom, rate: Number(u.rate), price: Number(u.price), listPrice: Number(u.price), discount: 0 } }), { disabled: !current })}
            {big('PRICE', <IconTag size={20} />, () => current && setAsk({ title: 'New unit price', value: current.price, apply: v => upd({ price: v }) }), { supOnly: true, disabled: !current })}
            {big('DISC', <Text fw={800}>-$</Text>, () => current && setAsk({ title: 'Discount amount for this line', value: current.discount, apply: v => upd({ discount: v }) }), { supOnly: true, disabled: !current })}
            {big('DISC %', <Text fw={800}>-%</Text>, () => current && setAsk({ title: 'Discount % for this line', value: 0, apply: v => upd(l => ({ discount: r2(l.qty * l.price * v / 100) })) }), { supOnly: true, disabled: !current })}
            {big('Stock', <IconListSearch size={20} />, () => current ? ok(`${current.item.code}: ${fq(current.item.qty_on_hand)} ${current.item.base_uom} in stock`) : setChecker(true))}
            {big('Delete', <IconTrash size={20} />, remove, { color: 'red', disabled: !current })}
          </div>
        </div>

        <div className="pos-right">
          <div className="pos-display">
            <Text size="xs" c="gray.5">{lines.length} lines · {fq(count)} items</Text>
            <Text className="pos-display-total">{total.toFixed(2)}</Text>
            <Text size="xs" c="gray.5">TOTAL ({posCompany?.currency_symbol})</Text>
          </div>
          <Group justify="space-between" px="sm" py={6} className="pos-cust">
            <Group gap={6}><IconUser size={18} /><Text fw={600}>{customer ? `${customer.code} · ${customer.name}` : 'Walk-in customer'}</Text></Group>
            <Button size="sm" variant="light" onClick={() => setCustOpen(true)}>{customer ? 'Change' : 'Customer'}</Button>
          </Group>
          <div className="pos-lines">
            {lines.map(l => (
              <div key={l.key} className={'pos-line touch' + (sel === l.key ? ' sel' : '')} onClick={() => setSel(l.key)} role="button" aria-label={`Select ${l.item.description}`}>
                <Group justify="space-between" wrap="nowrap" gap={6}>
                  <div style={{ minWidth: 0, flex: 1 }}><Text fw={700} lineClamp={1}>{l.item.description}</Text>
                    <Text size="sm" c="dimmed">{l.uom} × {l.price.toFixed(2)}{l.discount ? ` − ${l.discount.toFixed(2)}` : ''}</Text></div>
                  <ActionIcon size={44} variant="light" radius="md" onClick={e => { e.stopPropagation(); setSel(l.key); setLines(ls => ls.map(x => x.key === l.key ? { ...x, qty: Math.max(1, x.qty - 1) } : x)) }} aria-label="One less"><IconMinus size={20} /></ActionIcon>
                  <Text fw={800} size="lg" w={44} ta="center">{fq(l.qty)}</Text>
                  <ActionIcon size={44} variant="light" radius="md" onClick={e => { e.stopPropagation(); setSel(l.key); setLines(ls => ls.map(x => x.key === l.key ? { ...x, qty: Math.min(9999, x.qty + 1) } : x)) }} aria-label="One more"><IconPlus size={20} /></ActionIcon>
                  <Text fw={800} w={76} ta="right">{(l.qty * l.price - l.discount).toFixed(2)}</Text>
                </Group>
              </div>))}
            {!lines.length && <Stack align="center" py={40} gap={4}><IconHandFinger size={36} color="#bbb" /><Text c="dimmed">Tap a product to start a bill</Text></Stack>}
          </div>
          <SimpleGrid cols={3} spacing={6} px="sm" pt={6}>
            <Button h={48} variant="light" color="yellow" leftSection={<IconPlayerPause size={18} />} onClick={hold}>Hold</Button>
            <Button h={48} variant="light" color="yellow" leftSection={<IconPlayerPlay size={18} />} onClick={() => setResumeOpen(true)}>Resume{held.length ? ` (${held.length})` : ''}</Button>
            <Button h={48} variant="light" color="red" leftSection={<IconTrash size={18} />} onClick={() => { if (lines.length && window.confirm('Clean all lines of this bill?')) { setLines([]); setSel(null); setCustomer(null) } }}>Clean</Button>
            <Button h={48} variant="light" leftSection={<IconReceipt size={18} />} onClick={lastReceipt}>Last rcpt</Button>
            <Button h={48} variant="light" leftSection={<IconHistory size={18} />} onClick={openBills}>Bills</Button>
            <Button h={48} variant="light" color="orange" leftSection={<IconLock size={18} />} onClick={() => { if (lines.length) return ok('Finish or hold the current bill first.'); loadShift().then(() => setClosing(true)) }}>Close</Button>
          </SimpleGrid>
          <div className="pos-pay">
            <Button fullWidth h={72} fz={22} color="teal" disabled={!lines.length} onClick={() => setPaying(true)}>PAY {money(total)}</Button>
          </div>
        </div>
      </div>)
  const gridBody = (
      <div className="pos-body">
        <div className="pos-left">
          <form onSubmit={e => { e.preventDefault(); scan() }}>
            <Group gap={6} wrap="nowrap">
              <TextInput ref={scanRef} size="lg" autoFocus={!touchMode} style={{ flex: 1 }} leftSection={<IconBarcode />} placeholder="Scan barcode, or type code / name, or 5*CODE for quantity 5. Enter on empty = Pay"
                value={q} onChange={e => setQ(e.currentTarget.value)} rightSection={q ? <ActionIcon variant="subtle" onClick={() => { setQ(''); focusScan() }} aria-label="Clear"><IconX size={18} /></ActionIcon> : null} />
              <Button size="lg" variant="light" leftSection={<IconLayoutGrid size={18} />} onClick={() => setTouch(true)}>Products <Kbd ml={6}>F2</Kbd></Button>
            </Group>
          </form>
          <div className="pos-grid">
            <Table stickyHeader highlightOnHover verticalSpacing={6} fz="md">
              <Table.Thead><Table.Tr><Table.Th w={40}>#</Table.Th><Table.Th>Code</Table.Th><Table.Th>Description</Table.Th><Table.Th className="num">Qty</Table.Th><Table.Th>UOM</Table.Th>
                <Table.Th className="num">Price</Table.Th><Table.Th className="num">Disc</Table.Th><Table.Th className="num">Amount</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {lines.map((l, i) => (
                  <Table.Tr key={l.key} onClick={() => { setSel(l.key); focusScan() }} className={'clickable' + (sel === l.key ? ' pos-row-sel' : '')}>
                    <Table.Td>{i + 1}</Table.Td><Table.Td fw={600}>{l.item.code}</Table.Td><Table.Td>{l.item.description}</Table.Td>
                    <Table.Td className="num" fw={700}>{fq(l.qty)}</Table.Td><Table.Td>{l.uom}</Table.Td>
                    <Table.Td className="num" c={l.price !== l.listPrice ? 'orange.8' : undefined}>{l.price.toFixed(2)}</Table.Td>
                    <Table.Td className="num" c="red.7">{l.discount ? l.discount.toFixed(2) : ''}</Table.Td>
                    <Table.Td className="num" fw={700}>{(l.qty * l.price - l.discount).toFixed(2)}</Table.Td></Table.Tr>))}
                {!lines.length && <Table.Tr><Table.Td colSpan={8}><Stack align="center" py={50} gap={4}><IconBarcode size={40} color="#bbb" /><Text c="dimmed">Scan an item to start a new bill</Text></Stack></Table.Td></Table.Tr>}
              </Table.Tbody>
            </Table>
          </div>
          <div className="pos-fnbar">
            {fn('+', () => upd(l => ({ qty: l.qty + 1 })))}
            {fn('−', () => upd(l => ({ qty: Math.max(1, l.qty - 1) })))}
            {fn('QTY', () => current && setAsk({ title: 'Quantity', value: current.qty, apply: v => v > 9999 ? ok('Quantity can be at most 9999.') : upd({ qty: Math.max(0.0001, v) }) }))}
            {fn('x2', () => upd({ qty: 2 }))}
            {fn('x3', () => upd({ qty: 3 }))}
            {fn('UOM', () => upd(l => { const us = unitsOf(l.item); const i = us.findIndex((u: any) => u.uom === l.uom); const u = us[(i + 1) % us.length]; return { uom: u.uom, rate: Number(u.rate), price: Number(u.price), listPrice: Number(u.price), discount: 0 } }))}
            {fn('PRICE', () => current && setAsk({ title: 'New unit price', value: current.price, apply: v => upd({ price: v }) }), { k: 'F8', supOnly: true })}
            {fn('DISC', () => current && setAsk({ title: 'Discount amount for this line', value: current.discount, apply: v => upd({ discount: v }) }), { k: 'F9', supOnly: true })}
            {fn('DISC %', () => current && setAsk({ title: 'Discount % for this line', value: 0, apply: v => upd(l => ({ discount: r2(l.qty * l.price * v / 100) })) }), { supOnly: true })}
            {fn('5%', () => upd(l => ({ discount: r2(l.qty * l.price * 0.05) })), { supOnly: true })}
            {fn('10%', () => upd(l => ({ discount: r2(l.qty * l.price * 0.10) })), { supOnly: true })}
            {fn('Stock Bal', () => current ? ok(`${current.item.code}: ${fq(current.item.qty_on_hand)} ${current.item.base_uom} in stock`) : setChecker(true))}
            {fn('Delete', remove, { k: 'Del', color: 'red' })}
          </div>
        </div>

        <div className="pos-right">
          <div className="pos-display">
            <Text size="xs" c="gray.5">{current ? `${current.item.code} · ${fq(current.qty)} ${current.uom} × ${current.price.toFixed(2)}` : `${lines.length} lines · ${fq(count)} items`}</Text>
            <Text className="pos-display-total">{total.toFixed(2)}</Text>
            <Text size="xs" c="gray.5">TOTAL ({posCompany?.currency_symbol})</Text>
          </div>
          <Group justify="space-between" px="sm" py={6} className="pos-cust">
            <Group gap={6}><IconUser size={16} /><Text size="sm" fw={600}>{customer ? `${customer.code} · ${customer.name}` : 'Walk-in customer'}</Text></Group>
            <Button size="compact-xs" variant="light" onClick={() => setCustOpen(true)}>{customer ? 'Change' : 'Customer'}</Button>
          </Group>
          <SimpleGrid cols={3} spacing={6} p="sm">
            <Button variant="light" color="yellow" leftSection={<IconPlayerPause size={16} />} onClick={hold}>Hold <Kbd ml={4}>F4</Kbd></Button>
            <Button variant="light" color="yellow" leftSection={<IconPlayerPlay size={16} />} onClick={() => setResumeOpen(true)}>Resume{held.length ? ` (${held.length})` : ''}</Button>
            <Button variant="light" color="red" leftSection={<IconTrash size={16} />} onClick={() => { if (lines.length && window.confirm('Clean all lines of this bill?')) { setLines([]); setSel(null); setCustomer(null) } focusScan() }}>Clean All</Button>
            <Button variant="light" leftSection={<IconReceipt size={16} />} onClick={lastReceipt}>Last rcpt <Kbd ml={4}>F6</Kbd></Button>
            <Button variant="light" leftSection={<IconHistory size={16} />} onClick={openBills}>Bills / Void</Button>
            <Button variant="light" leftSection={<IconListSearch size={16} />} onClick={() => setChecker(true)}>Price check</Button>
            <Button variant="light" color="gray" leftSection={<IconArrowBigDownLines size={16} />} onClick={() => setCashMove('in')}>Cash In</Button>
            <Button variant="light" color="gray" leftSection={<IconArrowBigUpLines size={16} />} onClick={() => setCashMove('out')}>Cash Out</Button>
            <Button variant="light" color="orange" leftSection={<IconLock size={16} />} onClick={() => { if (lines.length) return ok('Finish or hold the current bill first.'); loadShift().then(() => setClosing(true)) }}>Close</Button>
          </SimpleGrid>
          <div style={{ flex: 1 }} />
          <div className="pos-pay">
            <SimpleGrid cols={2} spacing={6} mb={6}>
              {paytypes.slice(0, 4).map(p => <Button key={p.id} size="md" variant={p.kind === 'cash' ? 'filled' : 'light'} color={p.kind === 'cash' ? 'teal' : p.kind === 'card' ? 'blue' : 'grape'}
                disabled={!lines.length} onClick={() => setPaying(true)}>{p.name}</Button>)}
            </SimpleGrid>
            <Button fullWidth size="xl" color="teal" disabled={!lines.length} onClick={() => setPaying(true)}>PAY {money(total)} <Kbd ml="sm">F10</Kbd></Button>
          </div>
        </div>
      </div>)
  return (
    <div className={'pos-root' + (touchMode ? ' touch' : '')}>
      {top}
      {touchMode ? touchBody : gridBody}

      {dialogs}
      <Payment opened={paying} touch={touchMode} total={total} paytypes={paytypes} onClose={() => { setPaying(false); focusScan() }}
        onPaid={async (payments, tendered) => {
          const r = await api('/pos/sale', { body: {
            lines: lines.map(l => ({ item_id: l.item.id, qty: l.qty, uom: l.uom, discount: l.discount, unit_price: l.price !== l.listPrice ? l.price : null })),
            payments: payments.map(p => ({ paytype_id: p.paytype.id, amount: p.amount, reference: p.reference || null })), tendered, customer_id: customer?.id ?? null } })
          setPaying(false); setReceipt(r); setLines([]); setSel(null); setCustomer(null); loadShift(); loadItems()
        }} />
      <Products opened={touch} items={items} query={q} onClose={() => { setTouch(false); setQ(''); focusScan() }} onPick={it => { add(it); }} money={money} />
      <HeldBills opened={resumeOpen} held={held} onClose={() => { setResumeOpen(false); focusScan() }} onResume={resume} onDrop={no => setHeld(held.filter(x => x.no !== no))} />
      <Modal opened={custOpen} onClose={() => setCustOpen(false)} title="Customer for this bill" centered>
        <CustomerSelect size="md" label="Search code or name" value={customer?.id ?? null} onChange={(_, row) => { setCustomer(row || null); setCustOpen(false); focusScan() }} data-autofocus />
      </Modal>
      <AskNumber ask={ask} touch={touchMode} onClose={() => { setAsk(null); focusScan() }} />
    </div>
  )
}

function AskNumber({ ask, onClose, touch }: { ask: null | { title: string; value: number; apply: (v: number) => void }; onClose: () => void; touch?: boolean }) {
  const [v, setV] = useState<number>(0); const [typed, setTyped] = useState('')
  useEffect(() => { if (ask) { setV(ask.value); setTyped('') } }, [ask])
  if (touch) return (
    <Modal opened={!!ask} onClose={onClose} centered size="sm" title={<Text fw={700} size="lg">{ask?.title}</Text>}>
      <Text className="pos-pad-display">{typed || String(v)}</Text>
      <NumPad value={typed} onChange={setTyped} onEnter={() => { ask!.apply(typed === '' ? v : Number(typed)); onClose() }} />
    </Modal>
  )
  return (
    <Modal opened={!!ask} onClose={onClose} centered size="xs" title={<Text fw={700}>{ask?.title}</Text>}>
      <form onSubmit={e => { e.preventDefault(); ask!.apply(v); onClose() }}>
        <NumberInput size="xl" min={0} decimalScale={4} value={v} onChange={x => setV(Number(x) || 0)} styles={{ input: { textAlign: 'right', fontWeight: 700 } }} data-autofocus />
        <Button type="submit" fullWidth mt="md" size="md">OK</Button>
      </form>
    </Modal>
  )
}

/** Payment screen: up to 3 payment types, cash with change. */
function Payment({ opened, total, paytypes, onClose, onPaid, touch }: { opened: boolean; total: number; paytypes: any[]; onClose: () => void; onPaid: (p: Pay[], tendered: number | null) => Promise<void>; touch?: boolean }) {
  const { money } = useApp()
  const [pays, setPays] = useState<Pay[]>([]); const [active, setActive] = useState<any>(null); const [amount, setAmount] = useState(''); const [ref, setRef] = useState('')
  const [tendered, setTendered] = useState(''); const [busy, setBusy] = useState(false)
  const [padFor, setPadFor] = useState<'tendered' | 'amount'>('tendered')   // touch mode: which box the number pad types into
  useEffect(() => { if (opened) { const cash = paytypes.find(p => p.kind === 'cash'); setPays([]); setActive(cash); setAmount(''); setRef(''); setTendered('') } }, [opened])
  const paid = r2(pays.reduce((s, p) => s + p.amount, 0)); const remaining = r2(total - paid)
  const cashPart = r2(pays.filter(p => p.paytype.kind === 'cash').reduce((s, p) => s + p.amount, 0))
  const pending = active && remaining > 0 ? Math.min(remaining, amount === '' ? remaining : Number(amount)) : 0
  const willCash = cashPart + (active?.kind === 'cash' ? pending : 0)
  const given = tendered === '' ? willCash : Number(tendered)
  const change = r2(given - willCash)
  const addPay = () => {
    if (!active || pending <= 0) return
    if (pays.length >= 3) return ok('A bill can be split over at most 3 payment types.')
    setPays([...pays, { paytype: active, amount: r2(pending), reference: ref }]); setAmount(''); setRef('')
  }
  const finish = async () => {
    const all = remaining > 0 && active ? [...pays, { paytype: active, amount: r2(pending), reference: ref }] : pays
    if (r2(all.reduce((s, p) => s + p.amount, 0)) !== total) return ok(`Still ${money(remaining - pending)} to pay.`)
    setBusy(true)
    try { await onPaid(all, all.some(p => p.paytype.kind === 'cash') ? given : null) } finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={onClose} size="lg" centered title={<Text fw={700}>Payment</Text>}>
      <Group justify="space-between" align="flex-end" mb="sm">
        <div><Text c="dimmed" size="sm">Bill total</Text><Text className="pos-total">{money(total)}</Text></div>
        <div style={{ textAlign: 'right' }}><Text c="dimmed" size="sm">Still to pay</Text><Text className="pos-total" c={remaining > 0 ? 'orange.8' : 'teal'}>{money(remaining)}</Text></div>
      </Group>
      <SimpleGrid cols={paytypes.length > 4 ? 5 : paytypes.length} spacing={6}>
        {paytypes.map(p => <Button key={p.id} size="md" px={4} variant={active?.id === p.id ? 'filled' : 'light'} color={p.kind === 'cash' ? 'teal' : p.kind === 'card' ? 'blue' : 'grape'}
          onClick={() => { setActive(p); setAmount(''); setPadFor(p.kind === 'cash' ? 'tendered' : 'amount') }} disabled={remaining <= 0}>{p.name}</Button>)}
      </SimpleGrid>
      {remaining > 0 && active && <Group grow mt="sm" align="flex-end">
        <TextInput size="md" label={`${active.name} amount`} placeholder={remaining.toFixed(2)} value={amount} onChange={e => setAmount(e.currentTarget.value.replace(/[^0-9.]/g, ''))}
          readOnly={touch} inputMode={touch ? 'none' : 'decimal'} onFocus={() => setPadFor('amount')} onClick={() => setPadFor('amount')}
          styles={touch && padFor === 'amount' ? { input: { borderColor: 'var(--mantine-color-teal-6)', borderWidth: 2 } } : undefined} />
        {active.kind !== 'cash' && <TextInput size="md" label="Approval / ref no." value={ref} onChange={e => setRef(e.currentTarget.value)} />}
        {(pays.length < 2) && <Button size="md" variant="light" onClick={addPay}>Split: add another payment</Button>}
      </Group>}
      {touch && willCash <= 0 && remaining > 0 && <div style={{ marginTop: 8 }}><NumPad size={42} value={amount} onChange={setAmount} /></div>}
      {pays.length > 0 && <Table mt="sm" fz="sm"><Table.Tbody>{pays.map((p, i) => <Table.Tr key={i}><Table.Td>{p.paytype.name}{p.reference ? ` · ${p.reference}` : ''}</Table.Td>
        <Table.Td className="num" fw={600}>{money(p.amount)}</Table.Td><Table.Td w={30}><ActionIcon size="sm" variant="subtle" color="red" onClick={() => setPays(pays.filter((_, j) => j !== i))} aria-label="Remove"><IconX size={14} /></ActionIcon></Table.Td></Table.Tr>)}</Table.Tbody></Table>}
      {willCash > 0 && <>
        <TextInput mt="md" size="xl" label="Cash received" value={tendered} placeholder={willCash.toFixed(2)} onChange={e => setTendered(e.currentTarget.value.replace(/[^0-9.]/g, ''))}
          readOnly={touch} inputMode={touch ? 'none' : 'decimal'} onFocus={() => setPadFor('tendered')} onClick={() => setPadFor('tendered')}
          styles={{ input: { textAlign: 'right', fontWeight: 700, ...(touch && padFor === 'tendered' ? { borderColor: 'var(--mantine-color-teal-6)', borderWidth: 2 } : {}) } }} data-autofocus={!touch} />
        <SimpleGrid cols={4} spacing={6} mt="xs">
          <Button variant="light" onClick={() => setTendered(willCash.toFixed(2))}>Exact</Button>
          {quickCash(willCash).map(n => <Button key={n} variant="light" onClick={() => setTendered(String(n))}>{money(n)}</Button>)}
        </SimpleGrid>
        {touch && <div style={{ marginTop: 8 }}><NumPad size={42} value={padFor === 'amount' ? amount : tendered} onChange={padFor === 'amount' ? setAmount : setTendered} /></div>}
        <Group justify="space-between" mt="md" p="md" className={change < 0 ? 'pos-change short' : 'pos-change'}>
          <Text fw={600}>{change < 0 ? 'Still short' : 'Change to give'}</Text><Text fw={800} size="28px">{money(Math.abs(change))}</Text>
        </Group>
      </>}
      <Button fullWidth size="xl" mt={touch ? "sm" : "lg"} color="teal" loading={busy} disabled={(willCash > 0 && change < 0) || (remaining - pending > 0.001)} onClick={finish}>Complete bill</Button>
    </Modal>
  )
}

function Receipt({ r, onClose }: { r: any; onClose: () => void }) {
  const { money } = useApp()
  return (
    <Modal opened={!!r} onClose={onClose} size="sm" centered withCloseButton={false}>
      {r && <>
        <div className="receipt-print">
          <Text ta="center" fw={800}>{r.company}</Text>
          <Text ta="center" size="xs">Cash sale {r.doc_no} · Counter C1</Text>
          <Text ta="center" size="xs">{new Date(r.posted_at).toLocaleString('en-GB')} · {r.cashier}</Text>
          {r.customer && <Text ta="center" size="xs">Customer: {r.customer}</Text>}
          {r.status === 'cancelled' && <Text ta="center" fw={800} c="red">*** VOIDED ***</Text>}
          <div className="receipt-rule" />
          <Table fz="xs" verticalSpacing={2} horizontalSpacing={2}><Table.Tbody>
            {r.lines.map((l: any, i: number) => <Table.Tr key={i}><Table.Td>{l.description}<br /><Text span size="xs" c="dimmed">{fq(l.qty)} {l.uom} × {Number(l.unit_price).toFixed(2)}{Number(l.discount) ? ` − ${Number(l.discount).toFixed(2)}` : ''}</Text></Table.Td>
              <Table.Td className="num">{Number(l.amount).toFixed(2)}</Table.Td></Table.Tr>)}
          </Table.Tbody></Table>
          <div className="receipt-rule" />
          {Number(r.discount) > 0 && <Group justify="space-between"><Text size="sm">You saved</Text><Text size="sm">{money(r.discount)}</Text></Group>}
          <Group justify="space-between"><Text fw={800}>TOTAL</Text><Text fw={800}>{money(r.total)}</Text></Group>
          {r.payments.map((p: any, i: number) => <Group key={i} justify="space-between"><Text size="sm">{p.name}{p.reference ? ` (${p.reference})` : ''}</Text><Text size="sm">{money(p.amount)}</Text></Group>)}
          {r.payments.some((p: any) => p.kind === 'cash') && <><Group justify="space-between"><Text size="sm">Cash received</Text><Text size="sm">{money(r.tendered)}</Text></Group>
            <Group justify="space-between"><Text size="sm" fw={700}>Change</Text><Text size="sm" fw={700}>{money(r.change)}</Text></Group></>}
          <div className="receipt-rule" />
          <Text ta="center" size="xs">Thank you! Please come again.</Text>
        </div>
        {Number(r.change) > 0 && <Text ta="center" mt="md" fw={800} size="xl" c="teal">Give change: {money(r.change)}</Text>}
        <Group grow mt="md">
          <Button variant="default" leftSection={<IconPrinter size={18} />} onClick={() => window.print()}>Print</Button>
          <Button onClick={onClose} data-autofocus>Next bill <Kbd ml="sm">Enter</Kbd></Button>
        </Group>
      </>}
    </Modal>
  )
}

/** Touch mode: product buttons by category (SQL-POS touch screen). */
function Products({ opened, items, query, onClose, onPick, money }: { opened: boolean; items: any[]; query: string; onClose: () => void; onPick: (it: any) => void; money: any }) {
  const [group, setGroup] = useState<string | null>(null); const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 120)
  useEffect(() => { if (opened) setQ(query) }, [opened])
  const groups = useMemo(() => [...new Set(items.map(i => i.item_group).filter(Boolean))].sort(), [items])
  const shown = items.filter(i => (!group || i.item_group === group) && (!dq || (i.code + ' ' + i.description).toLowerCase().includes(dq.toLowerCase()))).slice(0, 150)
  return (
    <Modal opened={opened} onClose={onClose} fullScreen title={<Text fw={700}>Products (tap to add, Esc when done)</Text>}>
      <TextInput size="md" placeholder="Filter" value={q} onChange={e => setQ(e.currentTarget.value)} mb="xs" data-autofocus />
      <ScrollArea type="never" mb="xs"><Group gap={6} wrap="nowrap">
        <Button size="xs" radius="xl" style={{ flexShrink: 0 }} variant={group ? 'default' : 'filled'} onClick={() => setGroup(null)}>All</Button>
        {groups.map(g => <Button key={g} size="xs" radius="xl" style={{ flexShrink: 0 }} variant={group === g ? 'filled' : 'default'} onClick={() => setGroup(group === g ? null : g)}>{g}</Button>)}
      </Group></ScrollArea>
      <SimpleGrid cols={{ base: 2, sm: 4, lg: 6 }} spacing={8}>
        {shown.map(it => {
          const u = (it.uoms || []).find((x: any) => Number(x.price) > 0) || { uom: it.base_uom, price: it.sell_price }
          const noPrice = !(Number(u.price) > 0)
          return <UnstyledButton key={it.id} className="pos-tile" style={noPrice ? { opacity: 0.5 } : undefined} onClick={() => { onPick(it); if (!noPrice) ok(`${it.code} added`) }}>
            <Text size="sm" fw={600} lineClamp={2} lh={1.25}>{it.description}</Text><Text size="xs" c="dimmed">{it.code}</Text>
            <Group justify="space-between" mt="auto" wrap="nowrap">{noPrice ? <Text size="sm" c="orange.8" fw={600}>No price</Text> : <Text fw={800} c="var(--mantine-color-blue-text)">{money(u.price)}<Text span size="xs" c="dimmed" fw={500}> /{u.uom}</Text></Text>}
              <Badge size="xs" variant="light" color={Number(it.qty_on_hand) <= 0 ? 'red' : 'teal'}>{fq(it.qty_on_hand)}</Badge></Group>
          </UnstyledButton>
        })}
      </SimpleGrid>
    </Modal>
  )
}

function PriceChecker({ opened, items, onClose }: { opened: boolean; items: any[]; onClose: () => void }) {
  const { money } = useApp(); const [q, setQ] = useState(''); const [it, setIt] = useState<any>(null)
  const check = async (e: any) => {
    e.preventDefault()
    try { const r = await api(`/items/barcode/${encodeURIComponent(q.trim())}`, { quiet: true }); setIt(items.find(i => i.id === r.id) || await api(`/items/${r.id}`)) }
    catch { const h = items.filter(i => (i.code + ' ' + i.description).toLowerCase().includes(q.trim().toLowerCase())); setIt(h[0] || null); if (!h.length) ok('Not found') }
    setQ('')
  }
  return (
    <Modal opened={opened} onClose={() => { setIt(null); onClose() }} centered title={<Text fw={700}>Price checker</Text>}>
      <form onSubmit={check}><TextInput size="lg" leftSection={<IconBarcode />} placeholder="Scan or type item" value={q} onChange={e => setQ(e.currentTarget.value)} data-autofocus /></form>
      {it && <Stack mt="md" gap={4}>
        <Text fw={700} size="lg">{it.description}</Text><Text c="dimmed">{it.code}</Text>
        {(it.uoms || []).map((u: any) => <Group key={u.uom} justify="space-between"><Text>{u.uom}{Number(u.rate) !== 1 ? ` (${fq(u.rate)} ${it.base_uom})` : ''}</Text><Text fw={800} size="lg">{Number(u.price) > 0 ? money(u.price) : 'No price'}</Text></Group>)}
        <Badge mt="xs" size="lg" variant="light" color={Number(it.qty_on_hand) <= 0 ? 'red' : 'teal'}>{fq(it.qty_on_hand)} {it.base_uom} in stock</Badge>
      </Stack>}
    </Modal>
  )
}

function HeldBills({ opened, held, onClose, onResume, onDrop }: { opened: boolean; held: any[]; onClose: () => void; onResume: (h: any) => void; onDrop: (no: number) => void }) {
  const { money } = useApp()
  return (
    <Modal opened={opened} onClose={onClose} centered title={<Text fw={700}>Held bills</Text>}>
      {held.length ? <Table fz="sm"><Table.Tbody>{held.map(h => <Table.Tr key={h.no}>
        <Table.Td fw={700}>#{h.no}</Table.Td><Table.Td>{new Date(h.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })} · {h.lines.length} lines{h.customer ? ` · ${h.customer.name}` : ''}</Table.Td>
        <Table.Td className="num" fw={600}>{money(h.total)}</Table.Td>
        <Table.Td><Group gap={4} wrap="nowrap"><Button size="compact-sm" onClick={() => onResume(h)}>Resume</Button>
          <ActionIcon variant="subtle" color="red" onClick={() => window.confirm(`Delete held bill #${h.no}?`) && onDrop(h.no)} aria-label="Delete"><IconTrash size={16} /></ActionIcon></Group></Table.Td></Table.Tr>)}</Table.Tbody></Table>
        : <Text c="dimmed">No held bills.</Text>}
    </Modal>
  )
}
