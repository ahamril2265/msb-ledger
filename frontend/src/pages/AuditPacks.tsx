import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ActionIcon, Alert, Badge, Button, Checkbox, Group, Modal, NumberInput, Paper, ScrollArea, Stack, Table, Tabs, Text, TextInput, Textarea, Title, Tooltip,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { IconCopy, IconEye, IconEyeOff, IconFileSpreadsheet, IconFileTypePdf, IconLock, IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { api, ok, session } from '../api'
import { useApp, fmtDate } from '../app-context'

const iso = (d: Date | null) => d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10) : ''
const SHOW_ROWS = 400       // long listings (ledger, trail) are shown in part here; the PDF and Excel have every row

interface Col { key: string; label: string; kind: 'text' | 'money' | 'qty' | 'date' }
interface Row { key: string; kind: string; label: string; cells: Record<string, any>; edited?: Record<string, any>; label_original?: string; hidden?: boolean }
interface Rep { key: string; title: string; default_title: string; subtitle: string; editable: boolean; columns: Col[]; rows: Row[]; note: string; warnings: string[] }

const fmt = (c: Col, v: any) => {
  if (v === null || v === undefined || v === '') return ''
  if (c.kind === 'money') { const n = Number(v); const s = Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); return n < 0 ? `(${s})` : s }
  if (c.kind === 'qty') return Number(v).toLocaleString('en-US', { maximumFractionDigits: 4 })
  return String(v)
}

async function download(id: number, kind: 'pdf' | 'xlsx') {
  const r = await fetch(`/api/audit-packs/${id}/file/${kind}`, { headers: { Authorization: 'Bearer ' + session.token(), 'X-Company': session.company(), 'X-Client': 'msb-2' } })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Could not create the file.')
  const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || `audit-pack.${kind}`
  const url = URL.createObjectURL(await r.blob()); const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url)
}

/** List of audit packs + new pack (owner). */
export function AuditPacks() {
  const { me, company, companyId, tick } = useApp(); const nav = useNavigate()
  const owner = me!.user.role === 'admin'
  const [rows, setRows] = useState<any[] | null>(null); const [open, setOpen] = useState(false)
  const yearStart = () => { const t = new Date(); const m = (company?.fiscal_year_start || 1) - 1; const y = t.getMonth() >= m ? t.getFullYear() : t.getFullYear() - 1; return new Date(y, m, 1) }
  const [f, setF] = useState({ from: yearStart(), to: new Date(), title: '', compare: true }); const [busy, setBusy] = useState(false)
  useEffect(() => { if (companyId !== 'ALL') api('/audit-packs').then(setRows) }, [companyId, tick])
  if (companyId === 'ALL') return <Alert>Choose one company at the top first: an audit pack is for one company.</Alert>
  const create = async () => {
    setBusy(true)
    try { const r = await api<{ id: number }>('/audit-packs', { body: { date_from: iso(f.from), date_to: iso(f.to), title: f.title || null, compare: f.compare } }); nav(`/audit/${r.id}`) } finally { setBusy(false) }
  }
  return (
    <>
      <Group justify="space-between" mb="md"><div><Title order={2}>Audit pack</Title>
        <Text c="dimmed" size="sm">The period's statements, ledger, journals and audit trail in one PDF and one Excel workbook. {owner ? 'You can reword lines, add notes and change figures (each change is listed with its reason) before finalising.' : 'Only the owner can edit or finalise a pack.'}</Text></div>
        {owner && <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen(true)}>New audit pack</Button>}</Group>
      <Paper withBorder radius="md">
        <Table highlightOnHover verticalSpacing="sm">
          <Table.Thead><Table.Tr><Table.Th>Title</Table.Th><Table.Th>Period</Table.Th><Table.Th>Status</Table.Th><Table.Th>Last change</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows?.map(p => <Table.Tr key={p.id} className="clickable" onClick={() => nav(`/audit/${p.id}`)}>
              <Table.Td fw={600}>{p.title}</Table.Td><Table.Td>{fmtDate(p.date_from)} – {fmtDate(p.date_to)}</Table.Td>
              <Table.Td>{p.status === 'final' ? <Badge color="teal" variant="light">Final · {p.finalized_by_name}</Badge> : <Badge color="gray" variant="light">Draft</Badge>}</Table.Td>
              <Table.Td>{new Date(p.updated_at).toLocaleString('en-GB')}</Table.Td></Table.Tr>)}
            {rows && !rows.length && <Table.Tr><Table.Td colSpan={4}><Text c="dimmed" ta="center" py="lg">No audit packs yet.</Text></Table.Td></Table.Tr>}
          </Table.Tbody>
        </Table>
      </Paper>
      <Modal opened={open} onClose={() => setOpen(false)} title="New audit pack">
        <Stack>
          <Group grow><DateInput label="From" valueFormat="DD MMM YYYY" value={f.from} onChange={d => d && setF({ ...f, from: d })} />
            <DateInput label="To" valueFormat="DD MMM YYYY" value={f.to} onChange={d => d && setF({ ...f, to: d })} /></Group>
          <TextInput label="Title (optional)" placeholder={`${company?.name}: audit pack …`} value={f.title} onChange={e => setF({ ...f, title: e.currentTarget.value })} />
          <Checkbox label="Compare with the same period a year earlier" checked={f.compare} onChange={e => setF({ ...f, compare: e.currentTarget.checked })} />
          <Group justify="flex-end"><Button variant="default" onClick={() => setOpen(false)}>Cancel</Button><Button loading={busy} onClick={create}>Create</Button></Group>
        </Stack>
      </Modal>
    </>
  )
}

/** One audit pack: owner edits (wording, notes, figures with reasons), downloads, finalise. */
export function AuditPackView() {
  const { id } = useParams(); const nav = useNavigate(); const { companyId, me } = useApp()
  const [p, setP] = useState<any>(null); const [tab, setTab] = useState<string | null>('pl'); const [busy, setBusy] = useState('')
  const [figure, setFigure] = useState<null | { rep: Rep; row: Row; col: Col }>(null); const [fv, setFv] = useState<number | string>(''); const [reason, setReason] = useState('')
  const [label, setLabel] = useState<null | { rep: Rep; row: Row }>(null); const [lv, setLv] = useState('')
  const [fin, setFin] = useState(false); const [lock, setLock] = useState(true)
  const [head, setHead] = useState({ title: '', prepared_by: '', approved_by: '', cover_note: '' })
  const load = () => api(`/audit-packs/${id}`).then(d => { setP(d); setHead({ title: d.title, prepared_by: d.prepared_by || '', approved_by: d.approved_by || '', cover_note: d.cover_note || '' }) })
  useEffect(() => { load() }, [id, companyId])
  const edits = useMemo(() => ({ titles: {}, notes: {}, labels: {}, hidden: [], values: {}, ...(p?.edits || {}) }), [p])
  if (!p) return null
  const can = p.can_edit
  const save = async (next: any = edits, h = head, msg = 'Saved') => {
    setBusy('save')
    try { await api(`/audit-packs/${id}`, { method: 'PUT', body: { ...h, edits: next } }); ok(msg); await load() } finally { setBusy('') }
  }
  const setEdit = (fn: (e: any) => void) => { const e = JSON.parse(JSON.stringify(edits)); fn(e); return e }
  const get = async (kind: 'pdf' | 'xlsx') => { setBusy(kind); try { await download(p.id, kind) } catch (e: any) { ok(e.message) } finally { setBusy('') } }
  const reps: Rep[] = p.reports
  const nEdits = (reps.find(r => r.key === 'edits')?.rows || []).filter(r => r.kind === 'line').length
  return (
    <>
      <Group justify="space-between" mb="xs" align="flex-start">
        <div><Group gap="xs"><Title order={2}>{p.title}</Title>{p.status === 'final' ? <Badge color="teal">Final</Badge> : <Badge color="gray">Draft</Badge>}</Group>
          <Text c="dimmed" size="sm">{fmtDate(p.date_from)} – {fmtDate(p.date_to)} · {nEdits ? `${nEdits} change${nEdits > 1 ? 's' : ''} from the ledger, listed in the schedule of edits` : 'every figure as recorded in the ledger'}
            {p.status === 'final' && ` · finalised by ${p.finalized_by} on ${new Date(p.finalized_at).toLocaleString('en-GB')}`}</Text></div>
        <Group gap="xs">
          <Button variant="light" leftSection={<IconFileTypePdf size={16} />} loading={busy === 'pdf'} onClick={() => get('pdf')}>PDF</Button>
          <Button variant="light" leftSection={<IconFileSpreadsheet size={16} />} loading={busy === 'xlsx'} onClick={() => get('xlsx')}>Excel</Button>
          {p.status === 'final' && me!.user.role === 'admin' && <Button variant="default" leftSection={<IconCopy size={16} />} onClick={async () => { const r = await api<{ id: number }>(`/audit-packs/${id}/copy`, { method: 'POST' }); nav(`/audit/${r.id}`) }}>Revise (copy)</Button>}
          {can && <Button color="teal" leftSection={<IconLock size={16} />} onClick={() => setFin(true)}>Finalise</Button>}
          {can && <ActionIcon size="lg" variant="subtle" color="red" aria-label="Delete draft" onClick={async () => { if (window.confirm('Delete this draft pack?')) { await api(`/audit-packs/${id}`, { method: 'DELETE' }); nav('/audit') } }}><IconTrash size={18} /></ActionIcon>}
        </Group>
      </Group>
      {p.status === 'final' && <Alert color="teal" variant="light" mb="sm">This pack is final: it can't change and downloads the same every time. To change anything, make a revised copy.</Alert>}
      {!can && p.status === 'draft' && <Alert color="gray" variant="light" mb="sm">Only the owner can edit or finalise this pack.</Alert>}

      <Paper withBorder radius="md" p="sm" mb="sm">
        <Group grow align="flex-start">
          <TextInput label="Title" value={head.title} readOnly={!can} onChange={e => setHead({ ...head, title: e.currentTarget.value })} />
          <TextInput label="Prepared by" value={head.prepared_by} readOnly={!can} onChange={e => setHead({ ...head, prepared_by: e.currentTarget.value })} />
          <TextInput label="Approved by" value={head.approved_by} readOnly={!can} onChange={e => setHead({ ...head, approved_by: e.currentTarget.value })} />
        </Group>
        <Textarea mt="xs" label="Notes on the cover page" autosize minRows={2} value={head.cover_note} readOnly={!can} onChange={e => setHead({ ...head, cover_note: e.currentTarget.value })} />
        {can && <Group justify="flex-end" mt="xs"><Button size="xs" loading={busy === 'save'} onClick={() => save(edits, head)}>Save cover details</Button></Group>}
      </Paper>

      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <ScrollArea type="never"><Tabs.List style={{ flexWrap: 'nowrap' }}>
          {reps.map(r => <Tabs.Tab key={r.key} value={r.key} style={{ whiteSpace: 'nowrap' }}
            rightSection={r.warnings.length ? <Badge size="xs" color="red" circle>!</Badge> : r.rows.some(x => x.edited || x.label_original) ? <Badge size="xs" color="yellow" circle>*</Badge> : null}>
            {r.default_title.replace(' (who owes us)', '').replace(' (what we owe)', '').replace(' (changes in the period)', '').replace(' statement', '').replace(' in the period', '')}</Tabs.Tab>)}
        </Tabs.List></ScrollArea>
        {reps.map(rep => (
          <Tabs.Panel key={rep.key} value={rep.key} pt="sm">
            <Group justify="space-between" align="flex-end" mb={4}>
              <div><Group gap={6}><Title order={4}>{rep.title}</Title>
                {can && rep.key !== 'edits' && <ActionIcon size="sm" variant="subtle" aria-label="Rename report" onClick={() => { const t = window.prompt('Title for this report', rep.title); if (t !== null) save(setEdit(e => { if (t.trim() && t.trim() !== rep.default_title) e.titles[rep.key] = t.trim(); else delete e.titles[rep.key] })) }}><IconPencil size={14} /></ActionIcon>}</Group>
                <Text size="sm" c="dimmed">{rep.subtitle}</Text></div>
              {can && rep.editable && <Text size="xs" c="dimmed">Click a figure to change it · <IconPencil size={11} /> rewords a line · <IconEyeOff size={11} /> hides a line with no amounts</Text>}
            </Group>
            {rep.warnings.map((w, i) => <Alert key={i} color="red" variant="light" mb="xs" p="xs">{w}</Alert>)}
            <Paper withBorder radius="md">
              <Table.ScrollContainer minWidth={rep.columns.length > 4 ? 900 : 560}>
                <Table verticalSpacing={4} fz="sm" striped={false}>
                  <Table.Thead><Table.Tr>{rep.columns.map(c => <Table.Th key={c.key} className={c.kind === 'money' || c.kind === 'qty' ? 'num' : undefined}>{c.label}</Table.Th>)}{can && rep.editable && <Table.Th w={70} />}</Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {rep.rows.slice(0, SHOW_ROWS).map(row => {
                      if (row.kind === 'heading' || row.kind === 'note') return <Table.Tr key={row.key} bg={row.kind === 'heading' ? 'var(--mantine-color-default-hover)' : undefined}>
                        <Table.Td colSpan={rep.columns.length + (can && rep.editable ? 1 : 0)} fw={row.kind === 'heading' ? 700 : 400} fs={row.kind === 'note' ? 'italic' : undefined}>{row.label}</Table.Td></Table.Tr>
                      const isTotal = row.kind === 'total' || row.kind === 'grand'
                      const zero = rep.columns.filter(c => c.kind === 'money' || c.kind === 'qty').every(c => !Number(row.cells[c.key] || 0))
                      const hidKey = `${rep.key}|${row.key}`; const hidden = edits.hidden.includes(hidKey)
                      return <Table.Tr key={row.key} style={{ opacity: hidden ? 0.4 : 1, borderTop: isTotal ? '1px solid var(--mantine-color-default-border)' : undefined }}>
                        {rep.columns.map(c => {
                          if (c.key === 'label') return <Table.Td key={c.key} fw={isTotal ? 700 : 400} bg={row.label_original ? 'var(--mantine-color-yellow-light)' : undefined}>
                            <Tooltip label={`Ledger wording: ${row.label_original}`} disabled={!row.label_original}><span>{row.label}</span></Tooltip></Table.Td>
                          const v = row.cells[c.key]; const ed = row.edited && c.key in row.edited
                          const editable = can && rep.editable && row.kind === 'line' && (c.kind === 'money' || c.kind === 'qty') && !(rep.key.match(/debtors|creditors/) && c.key === 'balance')
                          return <Table.Td key={c.key} className={c.kind === 'money' || c.kind === 'qty' ? 'num' : undefined} fw={isTotal ? 700 : 400}
                            bg={ed ? 'var(--mantine-color-yellow-light)' : undefined} style={editable ? { cursor: 'pointer', textDecoration: 'underline dotted' } : undefined}
                            onClick={editable ? () => { setFigure({ rep, row, col: c }); const cur = edits.values[`${rep.key}|${row.key}|${c.key}`]; setFv(cur ? Number(cur.value) : Number(v || 0)); setReason(cur?.reason || '') } : undefined}>
                            <Tooltip label={`Ledger figure: ${fmt(c, row.edited?.[c.key])}`} disabled={!ed}><span>{fmt(c, v)}{ed ? ' *' : ''}</span></Tooltip></Table.Td>
                        })}
                        {can && rep.editable && <Table.Td><Group gap={0} wrap="nowrap" justify="flex-end">
                          {row.kind === 'line' && <ActionIcon size="sm" variant="subtle" aria-label="Reword line" onClick={() => { setLabel({ rep, row }); setLv(row.label) }}><IconPencil size={14} /></ActionIcon>}
                          {row.kind === 'line' && zero && <ActionIcon size="sm" variant="subtle" aria-label={hidden ? 'Show line' : 'Hide line'}
                            onClick={() => save(setEdit(e => { e.hidden = hidden ? e.hidden.filter((x: string) => x !== hidKey) : [...e.hidden, hidKey] }), head, hidden ? 'Line shown' : 'Line hidden')}>{hidden ? <IconEye size={14} /> : <IconEyeOff size={14} />}</ActionIcon>}
                        </Group></Table.Td>}
                      </Table.Tr>
                    })}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
              {rep.rows.length > SHOW_ROWS && <Text size="xs" c="dimmed" p="xs">Showing the first {SHOW_ROWS} of {rep.rows.length} rows here. The PDF and Excel files contain every row.</Text>}
            </Paper>
            {rep.key !== 'edits' && <Textarea mt="sm" label="Note under this report" autosize minRows={2} readOnly={!can} defaultValue={rep.note} key={rep.key + rep.note}
              onBlur={e => { const t = e.currentTarget.value; if (can && t !== rep.note) save(setEdit(x => { if (t.trim()) x.notes[rep.key] = t; else delete x.notes[rep.key] }), head, 'Note saved') }} />}
          </Tabs.Panel>))}
      </Tabs>

      <Modal opened={!!figure} onClose={() => setFigure(null)} title="Change figure">
        {figure && <Stack>
          <Text size="sm"><b>{figure.rep.title}</b> · {figure.row.label} · {figure.col.label}</Text>
          <Text size="sm">Ledger figure: <b>{fmt(figure.col, figure.row.edited?.[figure.col.key] ?? figure.row.cells[figure.col.key])}</b></Text>
          <NumberInput label="Figure to report" value={fv} onChange={setFv} decimalScale={figure.col.kind === 'qty' ? 4 : 2} thousandSeparator data-autofocus />
          <Textarea label="Reason (printed in the schedule of edits)" required value={reason} onChange={e => setReason(e.currentTarget.value)} autosize minRows={2} />
          <Alert color="orange" variant="light" p="xs">The books don't change. The report shows this figure marked *, and the schedule of edits lists the ledger figure, this figure, the reason, you and the time. Totals on this report follow.</Alert>
          <Group justify="space-between">
            {figure.row.edited?.[figure.col.key] !== undefined ? <Button variant="subtle" color="gray" onClick={() => { save(setEdit(e => { delete e.values[`${figure.rep.key}|${figure.row.key}|${figure.col.key}`] }), head, 'Ledger figure restored'); setFigure(null) }}>Restore ledger figure</Button> : <span />}
            <Group><Button variant="default" onClick={() => setFigure(null)}>Cancel</Button>
              <Button disabled={reason.trim().length < 3 || fv === ''} onClick={() => { save(setEdit(e => { e.values[`${figure.rep.key}|${figure.row.key}|${figure.col.key}`] = { value: String(fv), reason: reason.trim() } }), head, 'Figure changed'); setFigure(null) }}>Use this figure</Button></Group>
          </Group>
        </Stack>}
      </Modal>
      <Modal opened={!!label} onClose={() => setLabel(null)} title="Reword line">
        {label && <Stack>
          <Text size="sm" c="dimmed">Ledger wording: {label.row.label_original || label.row.label}</Text>
          <TextInput label="Wording on the report" value={lv} onChange={e => setLv(e.currentTarget.value)} data-autofocus />
          <Group justify="flex-end"><Button variant="default" onClick={() => setLabel(null)}>Cancel</Button>
            <Button onClick={() => { const k = `${label.rep.key}|${label.row.key}`; save(setEdit(e => { if (lv.trim() && lv.trim() !== (label.row.label_original || label.row.label)) e.labels[k] = lv.trim(); else delete e.labels[k] }), head, 'Wording saved'); setLabel(null) }}>Save</Button></Group>
        </Stack>}
      </Modal>
      <Modal opened={fin} onClose={() => setFin(false)} title="Finalise this audit pack?">
        <Stack>
          <Text size="sm">Finalising freezes the pack exactly as it is now: the PDF and Excel will be the same every time, even if the books change later. It can't be edited or deleted afterwards (you can still make a revised copy).</Text>
          {nEdits > 0 && <Alert color="orange" variant="light" p="xs">{nEdits} change{nEdits > 1 ? 's' : ''} from the ledger will be included and listed in the schedule of edits.</Alert>}
          <Checkbox checked={lock} onChange={e => setLock(e.currentTarget.checked)} label={`Also lock the books up to ${fmtDate(p.date_to)}`} description="Nothing dated in the period can then be posted, edited or cancelled." />
          <Group justify="flex-end"><Button variant="default" onClick={() => setFin(false)}>Cancel</Button>
            <Button color="teal" loading={busy === 'fin'} onClick={async () => { setBusy('fin'); try { await api(`/audit-packs/${id}/finalize`, { body: { lock_period: lock } }); ok('Audit pack finalised'); setFin(false); load() } finally { setBusy('') } }}>Finalise</Button></Group>
        </Stack>
      </Modal>
    </>
  )
}
