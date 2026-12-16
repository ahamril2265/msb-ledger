import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Button, Group, Modal, NumberInput, SegmentedControl, Stack, Table, Text, TextInput, Badge } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { api, ok } from '../api'
import { useApp, today, fmtDate } from '../app-context'
import { AccountSelect, isBankOrCash } from './Pickers'

const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : today()
const r2 = (n: number) => Math.round(n * 100) / 100

/** Receive a customer payment (or pay a supplier) for one invoice, with everything filled in. */
export default function PaymentModal({ docId, opened, onClose, onDone }: { docId: number; opened: boolean; onClose: () => void; onDone: () => void }) {
  const { money } = useApp(); const nav = useNavigate()
  const [d, setD] = useState<any>(null); const [amount, setAmount] = useState(0); const [bank, setBank] = useState<number | null>(null)
  const [date, setDate] = useState(today()); const [ref, setRef] = useState(''); const [desc, setDesc] = useState(''); const [busy, setBusy] = useState(false)
  const [accounts, setAccounts] = useState<any[]>([])

  useEffect(() => {
    if (!opened) return
    api(`/payment-defaults/${docId}`).then(x => {
      setD(x); setAmount(Number(x.invoice.outstanding)); setBank(x.bank_account_id); setDate(today()); setRef(''); setDesc(x.description)
    }).catch(onClose)
    api('/accounts', { quiet: true }).then((a: any[]) => setAccounts(a.filter(isBankOrCash)))
  }, [opened, docId])

  // this invoice first, then the oldest other unpaid invoices, anything left stays on account
  const plan = useMemo(() => {
    if (!d) return { rows: [] as any[], left: 0 }
    let left = r2(amount); const rows: any[] = []
    for (const inv of [d.invoice, ...d.other_open]) {
      if (left <= 0) break
      const pay = r2(Math.min(Number(inv.outstanding), left)); left = r2(left - pay)
      rows.push({ ...inv, pay, full: pay >= Number(inv.outstanding) })
    }
    return { rows, left }
  }, [d, amount])

  if (!d) return <Modal opened={opened} onClose={onClose} title="Loading…">{null}</Modal>
  const cust = d.party === 'customer'
  const kind = (code: string) => accounts.find(a => a.id === bank)?.special === code
  const save = async () => {
    setBusy(true)
    try {
      const r = await api('/documents', { body: {
        doc_type: d.pay_type, doc_date: date, [cust ? 'customer_id' : 'supplier_id']: d.party_id, bank_account_id: bank,
        total: r2(amount), reference: ref || null, description: desc, post: true, lines: [],
        allocations: plan.rows.map(p => ({ to_doc_id: p.id, amount: p.pay })),
      } })
      ok(`${cust ? 'Receipt' : 'Payment'} ${r.doc_no} recorded for ${d.invoice.doc_no}`)
      onDone(); onClose()
    } finally { setBusy(false) }
  }
  const cashId = accounts.find(a => a.special === 'CASH')?.id, bankId = accounts.find(a => a.special === 'BANK')?.id

  return (
    <Modal opened={opened} onClose={onClose} size="lg" title={<Text fw={700}>{cust ? 'Receive payment' : 'Pay supplier'} for {d.invoice.doc_no}</Text>}>
      <Stack gap="sm">
        <Group justify="space-between">
          <div><Text size="sm" c="dimmed">{cust ? 'Customer' : 'Supplier'}</Text><Text fw={600}>{d.party_code} · {d.party_name}</Text></div>
          <div style={{ textAlign: 'right' }}><Text size="sm" c="dimmed">{d.invoice.doc_no} still owes</Text><Text fw={700} size="lg">{money(d.invoice.outstanding)}</Text></div>
        </Group>
        <Group grow align="flex-end">
          <NumberInput label="Amount" required min={0.01} decimalScale={2} thousandSeparator value={amount} onChange={v => setAmount(Number(v) || 0)} data-autofocus />
          <DateInput label="Date" valueFormat="DD MMM YYYY" value={new Date(date)} onChange={x => setDate(iso(x))} />
        </Group>
        <div>
          <Text size="sm" fw={500} mb={4}>{cust ? 'Paid into' : 'Paid from'}</Text>
          <Group gap="xs" align="flex-end">
            {bankId && cashId && <SegmentedControl value={kind('CASH') ? 'cash' : kind('BANK') ? 'bank' : ''} onChange={v => setBank(v === 'cash' ? cashId : bankId)}
              data={[{ label: 'Bank', value: 'bank' }, { label: 'Cash', value: 'cash' }]} />}
            <AccountSelect style={{ flex: 1 }} accountFilter={isBankOrCash} value={bank} onChange={id => setBank(id)} />
          </Group>
        </div>
        <Group grow>
          <TextInput label="Cheque / bank reference" placeholder="optional" value={ref} onChange={e => setRef(e.currentTarget.value)} />
          <TextInput label="Description" value={desc} onChange={e => setDesc(e.currentTarget.value)} />
        </Group>
        <div>
          <Text size="sm" fw={600} mb={4}>This payment will settle</Text>
          <Table fz="sm" verticalSpacing={4}>
            <Table.Tbody>
              {plan.rows.map(p => <Table.Tr key={p.id}>
                <Table.Td fw={p.id === d.invoice.id ? 700 : 400}>{p.doc_no}</Table.Td><Table.Td c="dimmed">{fmtDate(p.doc_date)}</Table.Td>
                <Table.Td className="num">{money(p.pay)}</Table.Td>
                <Table.Td>{p.full ? <Badge color="teal" variant="light" size="sm">paid in full</Badge> : <Badge color="orange" variant="light" size="sm">part-paid, {money(Number(p.outstanding) - p.pay)} left</Badge>}</Table.Td>
              </Table.Tr>)}
              {plan.left > 0 && <Table.Tr><Table.Td colSpan={2} c="dimmed">Left on the {cust ? "customer's" : "supplier's"} account as credit</Table.Td><Table.Td className="num">{money(plan.left)}</Table.Td><Table.Td /></Table.Tr>}
            </Table.Tbody>
          </Table>
          {d.other_open.length > 0 && <Text size="xs" c="dimmed" mt={4}>{d.other_open.length} other unpaid invoice{d.other_open.length > 1 ? 's' : ''}. Enter a bigger amount to pay them too, oldest first.</Text>}
        </div>
        {amount <= 0 && <Alert color="orange" p="xs">Enter an amount.</Alert>}
        <Group justify="space-between" mt="xs">
          <Button variant="subtle" size="xs" onClick={() => { onClose(); nav(`/new/${d.pay_type}?for=${d.invoice.id}`) }}>Open the full form instead</Button>
          <Group><Button variant="default" onClick={onClose}>Cancel</Button>
            <Button loading={busy} disabled={amount <= 0 || !bank} onClick={save}>Record payment of {money(amount)}</Button></Group>
        </Group>
      </Stack>
    </Modal>
  )
}
