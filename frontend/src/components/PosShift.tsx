import { useState } from 'react'
import { ActionIcon, Alert, Button, Checkbox, Group, Modal, NumberInput, SegmentedControl, Select, SimpleGrid, Table, Text, TextInput, Textarea } from '@mantine/core'
import { IconMinus, IconPlus } from '@tabler/icons-react'
import NumPad from './NumPad'
import { useTouchMode } from './touch'
import { api, ok } from '../api'
import { useApp } from '../app-context'

const r2 = (n: number) => Math.round(n * 100) / 100
// Brunei dollar notes and coins (Singapore notes are also accepted at par)
const DENOMS = [100, 50, 25, 20, 10, 5, 1, 0.5, 0.2, 0.1, 0.05, 0.01]

/** Opening Balance: the float counted into the drawer when the counter opens (SQL-POS "Open Counter"). */
export function OpenCounter({ opened, defaultFloat, places, onClose, onOpened }: { opened: boolean; places: { id: number; name: string }[]; defaultFloat: number; onClose: () => void; onOpened: (s: any) => void }) {
  const [float, setFloat] = useState<number>(defaultFloat); const [save, setSave] = useState(false); const [busy, setBusy] = useState(false)
  const [touch] = useTouchMode(); const [typed, setTyped] = useState('')
  // which stock this counter sells from: what this till used last time, otherwise the usual place (the server lists it first)
  const [place, setPlace] = useState<number | null>(null)
  const last = Number(localStorage.getItem('msb.pos.location')); const from = place ?? (places.find(p => p.id === last) || places[0])?.id
  const now = new Date()
  const open = async () => {
    setBusy(true)
    try { const r = await api('/pos/shift/open', { body: { opening_float: float, save_default: save, location_id: from } }); if (from) localStorage.setItem('msb.pos.location', String(from)); ok(`Counter opened (${r.shift.shift_no})`); onOpened(r.shift) } finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={onClose} centered size="sm" title={<Text fw={700}>Opening balance</Text>}>
      <Text ta="center" fw={800} size="xl" c="var(--mantine-color-blue-text)">{now.toLocaleDateString('en-GB')}</Text>
      <Text ta="center" fw={700} c="var(--mantine-color-blue-text)" mb="md">{now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })} ({now.toLocaleDateString('en-GB', { weekday: 'long' })})</Text>
      {touch ? <><Text size="sm" fw={500}>Opening balance (cash in the drawer)</Text><Text className="pos-pad-display">{typed || float.toFixed(2)}</Text></>
        : <NumberInput size="xl" label="Opening balance (cash in the drawer)" min={0} decimalScale={2} thousandSeparator value={float} onChange={v => setFloat(Number(v) || 0)}
        styles={{ input: { textAlign: 'right', fontWeight: 700 } }} data-autofocus />}
      <SimpleGrid cols={4} spacing={6} mt="sm">{[0, 50, 100, 200].map(n => <Button key={n} h={touch ? 52 : undefined} variant={float === n && !typed ? 'filled' : 'light'} onClick={() => { setFloat(n); setTyped('') }}>{n}</Button>)}</SimpleGrid>
      {touch && <div style={{ marginTop: 8 }}><NumPad size={52} value={typed} onChange={v => { setTyped(v); setFloat(Number(v) || 0) }} /></div>}
      {places.length > 1 && <Select mt="md" size={touch ? 'lg' : 'sm'} label="Sell stock from" allowDeselect={false} data={places.map(p => ({ value: String(p.id), label: p.name }))} value={String(from)} onChange={v => setPlace(Number(v))} />}
      <Checkbox mt="md" label="Save as default value" checked={save} onChange={e => setSave(e.currentTarget.checked)} />
      <Group grow mt="lg"><Button variant="default" h={touch ? 56 : undefined} onClick={onClose}>Cancel</Button><Button color="teal" size="md" h={touch ? 56 : undefined} loading={busy} onClick={open}>Open counter</Button></Group>
    </Modal>
  )
}

/** Cash In / Cash Out of the drawer during the shift. */
export function CashMove({ kind, onClose, onDone }: { kind: 'in' | 'out' | null; onClose: () => void; onDone: (s: any) => void }) {
  const { money } = useApp()
  const [amount, setAmount] = useState<number>(0); const [reason, setReason] = useState(''); const [target, setTarget] = useState('bank'); const [busy, setBusy] = useState(false)
  const [touch] = useTouchMode(); const [typed, setTyped] = useState('')
  const reasons = kind === 'in' ? ['Small change from the office', 'Float top-up'] : target === 'bank' ? ['Bank-in', 'Safe drop'] : ['Ice / drinks', 'Cleaning supplies', 'Transport']
  const save = async () => {
    setBusy(true)
    try { const r = await api('/pos/cash', { body: { kind, amount, reason, target } }); ok(`Cash ${kind} ${money(amount)} recorded`); onDone(r.shift); setAmount(0); setTyped(''); setReason(''); onClose() } finally { setBusy(false) }
  }
  return (
    <Modal opened={!!kind} onClose={onClose} centered size="sm" title={<Text fw={700}>{kind === 'in' ? 'Cash In (put money into the drawer)' : 'Cash Out (take money from the drawer)'}</Text>}>
      {touch ? <><Text size="sm" fw={500}>Amount</Text><Text className="pos-pad-display">{typed || '0.00'}</Text>
          <NumPad size={52} value={typed} onChange={v => { setTyped(v); setAmount(Number(v) || 0) }} /></>
        : <NumberInput size="xl" label="Amount" min={0} decimalScale={2} value={amount} onChange={v => setAmount(Number(v) || 0)} styles={{ input: { textAlign: 'right', fontWeight: 700 } }} data-autofocus />}
      {kind === 'out' && <SegmentedControl fullWidth mt="sm" value={target} onChange={setTarget} data={[{ label: 'Deposit to bank', value: 'bank' }, { label: 'Petty expense', value: 'expense' }]} />}
      {touch && <Group gap={6} mt="sm">{reasons.map(r => <Button key={r} size="sm" radius="xl" variant={reason === r ? 'filled' : 'default'} onClick={() => setReason(r)}>{r}</Button>)}</Group>}
      <TextInput mt="sm" label="Reason" placeholder={kind === 'in' ? 'e.g. more small change from the office' : 'e.g. bought ice / bank-in'} value={reason} onChange={e => setReason(e.currentTarget.value)} />
      <Group grow mt="lg"><Button variant="default" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={!amount || !reason.trim()} onClick={save}>Record cash {kind}</Button></Group>
    </Modal>
  )
}

/** Close Counter: count the drawer, compare with what the system expects, explain any difference. */
export function CloseCounter({ opened, shift, onClose, onClosed }: { opened: boolean; shift: any; onClose: () => void; onClosed: (z: any) => void }) {
  const { money } = useApp()
  const [counts, setCounts] = useState<Record<string, number>>({}); const [note, setNote] = useState(''); const [busy, setBusy] = useState(false)
  const [touch] = useTouchMode()
  if (!shift) return null
  const bump = (d: number, by: number) => setCounts(c => ({ ...c, [d]: Math.max(0, (c[d] || 0) + by) }))
  const counted = r2(DENOMS.reduce((s, d) => s + d * (counts[d] || 0), 0))
  const diff = r2(counted - Number(shift.expected_cash))
  const close = async () => {
    setBusy(true)
    try { const z = await api('/pos/shift/close', { body: { counted_cash: counted, note: note || null } }); onClosed(z); setCounts({}); setNote('') } finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={onClose} size="xl" centered title={<Text fw={700}>Close counter {shift.shift_no}</Text>}>
      <SimpleGrid cols={touch ? 1 : { base: 1, sm: 2 }} spacing={touch ? 'sm' : 'lg'}>
        <div>
          <Text fw={600} mb={4}>Counter summary</Text>
          <Table fz="sm" verticalSpacing={3}><Table.Tbody>
            <Table.Tr><Table.Td>Opened</Table.Td><Table.Td className="num">{new Date(shift.opened_at).toLocaleString('en-GB')}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>Bills</Table.Td><Table.Td className="num">{shift.sales}{shift.voids ? ` (+${shift.voids} voided)` : ''}</Table.Td></Table.Tr>
            {Object.values(shift.by_paytype).map((p: any) => <Table.Tr key={p.name}><Table.Td>{p.name}</Table.Td><Table.Td className="num">{money(p.total)}</Table.Td></Table.Tr>)}
            <Table.Tr><Table.Td fw={600}>Total sales</Table.Td><Table.Td className="num" fw={600}>{money(shift.gross)}</Table.Td></Table.Tr>
            {Number(shift.discounts) > 0 && <Table.Tr><Table.Td>Discounts given</Table.Td><Table.Td className="num">{money(shift.discounts)}</Table.Td></Table.Tr>}
            <Table.Tr><Table.Td>Opening balance</Table.Td><Table.Td className="num">{money(shift.opening_float)}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>+ Cash sales</Table.Td><Table.Td className="num">{money(shift.cash_sales)}</Table.Td></Table.Tr>
            {Number(shift.cash_in) > 0 && <Table.Tr><Table.Td>+ Cash in</Table.Td><Table.Td className="num">{money(shift.cash_in)}</Table.Td></Table.Tr>}
            {Number(shift.cash_out) > 0 && <Table.Tr><Table.Td>− Cash out</Table.Td><Table.Td className="num">{money(shift.cash_out)}</Table.Td></Table.Tr>}
            <Table.Tr><Table.Td fw={700}>Cash expected in drawer</Table.Td><Table.Td className="num" fw={700}>{money(shift.expected_cash)}</Table.Td></Table.Tr>
          </Table.Tbody></Table>
        </div>
        <div>
          <Text fw={600} mb={4}>Count the drawer</Text>
          {touch ? <SimpleGrid cols={{ base: 2, sm: 3 }} spacing={6} verticalSpacing={6}>
            {DENOMS.map(d => <Group key={d} gap={4} wrap="nowrap" className="pos-denom">
              <Text size="sm" fw={600} w={44}>{d >= 1 ? `$${d}` : `${Math.round(d * 100)}¢`}</Text>
              <ActionIcon size={44} variant="light" onClick={() => bump(d, -1)} aria-label={`One less ${d}`}><IconMinus size={18} /></ActionIcon>
              <Text fw={800} w={32} ta="center">{counts[d] || 0}</Text>
              <ActionIcon size={44} variant="light" onClick={() => bump(d, 1)} aria-label={`One more ${d}`}><IconPlus size={18} /></ActionIcon>
              <Button size="xs" h={44} px={6} variant="subtle" onClick={() => bump(d, 10)}>+10</Button>
            </Group>)}
          </SimpleGrid>
          : <SimpleGrid cols={2} spacing={6} verticalSpacing={6}>
            {DENOMS.map(d => <NumberInput key={d} size="xs" min={0} allowDecimal={false} label={d >= 1 ? `$${d} notes` : `${Math.round(d * 100)}¢ coins`}
              value={counts[d] || ''} onChange={v => setCounts({ ...counts, [d]: Number(v) || 0 })} />)}
          </SimpleGrid>}
        </div>
      </SimpleGrid>
      <Group justify="space-between" mt="lg" p="md" className={diff === 0 ? 'pos-change' : 'pos-change short'}>
        <div><Text size="sm">Counted {money(counted)} · expected {money(shift.expected_cash)}</Text>
          <Text fw={700}>{diff === 0 ? 'Drawer balances' : diff > 0 ? 'Drawer is OVER' : 'Drawer is SHORT'}</Text></div>
        <Text fw={800} size="26px">{diff === 0 ? '✓' : money(Math.abs(diff))}</Text>
      </Group>
      {diff !== 0 && <Textarea mt="sm" label="Explain the difference (required)" value={note} onChange={e => setNote(e.currentTarget.value)} autosize minRows={2} />}
      {counted === 0 && Number(shift.expected_cash) > 0 && <Alert mt="sm" color="orange" p="xs">Enter how many of each note and coin are in the drawer.</Alert>}
      <Group justify="flex-end" mt="md">
        <Button variant="default" onClick={onClose}>Keep selling</Button>
        <Button color="orange" loading={busy} disabled={diff !== 0 && !note.trim()} onClick={close}>Close counter and print report</Button>
      </Group>
    </Modal>
  )
}

/** Counter closing (Z) report, printable on the till printer. */
export function ZReport({ z }: { z: any }) {
  const { money } = useApp()
  const row = (k: string, v: string, b = false) => <Group justify="space-between" key={k}><Text size="sm" fw={b ? 800 : 400}>{k}</Text><Text size="sm" fw={b ? 800 : 400}>{v}</Text></Group>
  return (
    <div className="receipt-print">
      <Text ta="center" fw={800}>{z.company}</Text>
      <Text ta="center" fw={700}>COUNTER CLOSING REPORT</Text>
      <Text ta="center" size="xs">{z.shift_no} · Counter {z.counter} · {z.cashier}{z.location && z.location !== 'Main' ? ` · ${z.location}` : ''}</Text>
      <Text ta="center" size="xs">{new Date(z.opened_at).toLocaleString('en-GB')} – {new Date(z.closed_at).toLocaleString('en-GB')}</Text>
      <div className="receipt-rule" />
      {row('Bills', String(z.sales))}
      {z.voids > 0 && row('Voided', `${z.voids} (${money(z.voided_total)})`)}
      {Object.values(z.by_paytype).filter((p: any) => Number(p.total)).map((p: any) => row(p.name, money(p.total)))}
      {row('TOTAL SALES', money(z.gross), true)}
      {Number(z.discounts) > 0 && row('Discounts', money(z.discounts))}
      <div className="receipt-rule" />
      {row('Opening balance', money(z.opening_float))}
      {row('Cash sales', money(z.cash_sales))}
      {Number(z.cash_in) > 0 && row('Cash in', money(z.cash_in))}
      {Number(z.cash_out) > 0 && row('Cash out', money(z.cash_out))}
      {row('Cash expected', money(z.expected_cash))}
      {row('Cash counted', money(z.counted_cash))}
      {row(Number(z.difference) === 0 ? 'Difference' : Number(z.difference) > 0 ? 'OVER' : 'SHORT', money(Math.abs(Number(z.difference))), true)}
      {z.note && <Text size="xs" mt={4}>Note: {z.note}</Text>}
      <div className="receipt-rule" />
      <Text ta="center" size="xs">Signed: ____________________</Text>
    </div>
  )
}
