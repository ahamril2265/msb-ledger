import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ActionIcon, Alert, Button, Checkbox, ColorInput, Grid, Group, Loader, Modal, NumberInput, Paper, SegmentedControl, Select, Stack, Switch, Tabs, Text, TextInput, Textarea, Title, Tooltip } from '@mantine/core'
import { IconArrowBackUp, IconArrowDown, IconArrowForwardUp, IconArrowLeft, IconArrowUp, IconPlus, IconX } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp } from '../app-context'
import { PagesPreview, prepare, usePages, type Job } from './Sheet'
import { DesignerCanvas, DesignerPanel, SWATCHES, type Picked } from './Designer'
import { choiceKey } from './layout'
import { sampleData } from './data'
import { defaultTitle, usePrintSetup } from './setup'
import { KINDS, isReport, kindLabel, standard, type Band, type Col, type ColumnChoice, type Design, type PrintSetup, type Template } from './types'

export default function TemplateEditor() {
  const { id } = useParams(); const [params] = useSearchParams(); const { company, companyId, me } = useApp(); const nav = useNavigate(); const { setup, load } = usePrintSetup(companyId)
  if (me!.user.role !== 'admin') return <Alert>Only the owner can change templates.</Alert>
  if (!company) return <Alert>Choose one company at the top first.</Alert>
  if (!setup) return <Loader />
  const t = setup.templates.find(x => String(x.id) === (id === 'new' ? params.get('from') : id)); const kind = id === 'new' ? params.get('kind') ?? '' : t?.kind ?? ''
  if (!KINDS.some(k => k.key === kind)) return <Alert title="Template not found">It may have been deleted. <Button size="xs" variant="light" onClick={() => nav('/settings?tab=templates')}>Back to templates</Button></Alert>
  return <Editor key={`${companyId}:${id}:${kind}:${t?.id ?? ''}`} kind={kind} setup={setup} template={id === 'new' ? null : t!} from={id === 'new' ? t ?? null : null} reload={load} company={companyId} />
}

interface State { name: string; is_default: boolean; design: Design }
/** Changes with undo. Changes within half a second of each other (typing, holding an arrow key) count as one step. */
function useSteps(first: State) {
  const [now, setNow] = useState(first); const [past, setPast] = useState<State[]>([]); const [next, setNext] = useState<State[]>([]); const base = useRef(first); const last = useRef(0)
  const commit = useCallback((s: State) => {
    const t = Date.now(); const join = t - last.current < 500; last.current = t; const before = base.current; base.current = s
    if (!join) setPast(p => [...p.slice(-99), before])
    setNext([]); setNow(s)
  }, [])
  const undo = () => { if (past.length) { const s = past[past.length - 1]; setPast(past.slice(0, -1)); setNext([base.current, ...next]); base.current = s; last.current = 0; setNow(s) } }
  const redo = () => { if (next.length) { const s = next[0]; setNext(next.slice(1)); setPast([...past, base.current]); base.current = s; last.current = 0; setNow(s) } }
  const start = (s: State) => { base.current = s; last.current = 0; setPast([]); setNext([]); setNow(s) }
  return { now, live: setNow, commit, start, undo: past.length ? undo : undefined, redo: next.length ? redo : undefined }
}
const KEEP = 'msb.template.'          // unsaved work survives a wrong click or a reload (this browser tab only)
const read = (k: string): State | null => { try { return JSON.parse(sessionStorage.getItem(k) || 'null') } catch { return null } }
const write = (k: string, v: State | null) => { try { v ? sessionStorage.setItem(k, JSON.stringify(v)) : sessionStorage.removeItem(k) } catch { /* private window: only the safety net is missing */ } }

function Editor({ kind, setup, template, from, reload, company }: { kind: string; setup: PrintSetup; template: Template | null; from: Template | null; reload: () => Promise<void>; company: string }) {
  const nav = useNavigate(); const { me } = useApp(); const roll = kind === 'RECEIPT'; const report = isReport(kind)
  const [saved, setSaved] = useState<State>(() => { const s = template ?? from; return { name: template?.name ?? (from ? `${from.name} copy` : ''), is_default: template?.is_default ?? false, design: { ...standard(kind), ...s?.design } } })
  const slot = `${KEEP}${company}:${template?.id ?? `new:${kind}:${from?.id ?? ''}`}`; const [draft] = useState(() => read(slot)); const s = useSteps(draft ?? saved); const { now } = s; const d = now.design
  const dirty = JSON.stringify(now) !== JSON.stringify(saved); const [back, setBack] = useState(!!draft); const [leave, setLeave] = useState(false); const [plain, setPlain] = useState(false); const [busy, setBusy] = useState(false)
  const byHand = !!(d.header || d.footer); const [mode, setMode] = useState<'look' | 'arrange'>(byHand ? 'arrange' : 'look'); const [picked, setPicked] = useState<Picked | null>(null)
  useEffect(() => { write(slot, dirty ? now : null) }, [now, dirty])
  useEffect(() => { if (!dirty) return; const f = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener('beforeunload', f); return () => window.removeEventListener('beforeunload', f) }, [dirty])
  const set = (p: Partial<Design>) => s.commit({ ...now, design: { ...d, ...p } })
  const data = useMemo(() => sampleData(kind, defaultTitle(kind), { symbol: setup.company.currency_symbol, all: false, user: me!.user.full_name, places: 1 }), [kind, setup.company.currency_symbol])
  const job = useMemo<Job>(() => ({ kind, design: d, data, setup, user: me!.user.full_name }), [kind, d, data, setup])
  const v = usePages(job)

  useEffect(() => {          // Ctrl+Z and Ctrl+Y, except inside a text field, which has its own
    const f = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || (e.target as HTMLElement).closest?.('input, textarea')) return
      const k = e.key.toLowerCase(); const go = k === 'y' || (k === 'z' && e.shiftKey) ? s.redo : k === 'z' ? s.undo : undefined
      if (go) { e.preventDefault(); go() }
    }
    window.addEventListener('keydown', f); return () => window.removeEventListener('keydown', f)
  })
  useEffect(() => { if (mode === 'arrange' && !d.header && !d.footer) { setMode('look'); setPicked(null) } }, [mode, d])          // undone back to the automatic arrangement
  useEffect(() => { if (mode === 'arrange' && !d.header !== !d.footer && v.baked) s.start({ ...now, design: { ...d, header: d.header ?? v.baked[0], footer: d.footer ?? v.baked[1] } }) }, [mode, d, v.baked])
  const arrangeNow = () => { if (byHand) return setMode('arrange'); if (!v.baked) return; setMode('arrange'); set({ header: d.header ?? v.baked[0], footer: d.footer ?? v.baked[1] }) }
  /** A different page width: boxes placed by hand keep their place in proportion. */
  const setPage = (p: Partial<Design>) => {
    const old = prepare(job).room; const next = { ...d, ...p }; const room = prepare({ ...job, design: { ...next, header: null, footer: null } }).room; const k = room / old; const r = (x: number) => Math.round(x * 10) / 10
    const fit = (b: Band | null) => b && { ...b, boxes: b.boxes.map(x => ({ ...x, x: r(x.x * k), w: Math.min(r(x.w * k), r(room - x.x * k)) })) }
    set({ ...p, header: fit(d.header), footer: fit(d.footer) })
  }
  const save = async () => {
    if (!now.name.trim()) { setNoName(true); return }
    setBusy(true)
    try {
      const body = { kind, name: now.name.trim(), is_default: now.is_default, design: { ...d, signatures: d.signatures.filter(x => x.trim()) } }
      const r = await api<{ id: number }>(template ? `/print/templates/${template.id}` : '/print/templates', { method: template ? 'PUT' : 'POST', body, company })
      const clean = { ...now, name: body.name, design: body.design }; write(slot, null); setSaved(clean); s.start(clean); setBack(false); ok('Template saved'); await reload()
      if (!template) nav(`/settings/template/${r.id}`, { replace: true })
    } catch { /* shown already */ } finally { setBusy(false) }
  }
  const [noName, setNoName] = useState(false); const close = () => nav('/settings?tab=templates')
  const shared = { job, design: d, picked, setPicked, live: (x: Design) => s.live({ ...now, design: x }), commit: (x: Design) => s.commit({ ...now, design: x }) }
  return (
    <>
      {v.measurer}
      <Group justify="space-between" mb="md" align="flex-end">
        <Group align="flex-end"><ActionIcon variant="subtle" size="lg" onClick={() => dirty ? setLeave(true) : close()} aria-label="Back to templates"><IconArrowLeft /></ActionIcon>
          <div><Text size="sm" c="dimmed">Template for</Text><Title order={3}>{kindLabel(kind)}</Title></div></Group>
        <Group align="flex-end">
          <Group gap={4} mb={3}><Tooltip label="Undo (Ctrl+Z)"><ActionIcon size={30} variant="default" onClick={s.undo} disabled={!s.undo} aria-label="Undo"><IconArrowBackUp size={16} /></ActionIcon></Tooltip>
            <Tooltip label="Redo (Ctrl+Y)"><ActionIcon size={30} variant="default" onClick={s.redo} disabled={!s.redo} aria-label="Redo"><IconArrowForwardUp size={16} /></ActionIcon></Tooltip></Group>
          <TextInput label="Template name" placeholder="For example Bank copy" w={230} maxLength={60} value={now.name} error={noName && !now.name.trim() ? 'Give it a name' : undefined} onChange={e => s.commit({ ...now, name: e.currentTarget.value })} />
          <Checkbox label="Use as the default" checked={now.is_default} onChange={e => s.commit({ ...now, is_default: e.currentTarget.checked })} mb={8} />
          <Button onClick={save} loading={busy} disabled={!dirty && !!template}>Save template</Button>
        </Group>
      </Group>
      {back && <Alert mb="md" variant="light" withCloseButton onClose={() => setBack(false)}>These are changes you hadn't saved yet. <Button size="compact-xs" variant="subtle" onClick={() => { s.start(saved); setBack(false) }}>Discard them</Button></Alert>}
      <Grid gutter="md">
        <Grid.Col span={{ base: 12, md: 4 }}><Paper withBorder radius="md" p="md">
          <SegmentedControl fullWidth mb="md" value={mode} onChange={m => m === 'arrange' ? arrangeNow() : (setMode('look'), setPicked(null))} data={[{ value: 'look', label: 'Options' }, { value: 'arrange', label: 'Drag and drop' }]} />
          {mode === 'arrange' ? <DesignerPanel {...shared} onAutomatic={() => setPlain(true)} /> : <Options {...{ d, set, setPage, data: data.tables[0]?.columns ?? [], roll, report, byHand, extra: data.tables.some(t => t.optional) }} />}
        </Paper></Grid.Col>
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Text size="sm" c="dimmed" mb="xs">{mode === 'arrange' ? 'Drag the boxes. The table in the middle is only shown for orientation.' : 'Preview with example figures. When you print, the real ones are used.'}</Text>
          <div className="template-stage">{mode === 'arrange' && d.header && d.footer ? <DesignerCanvas {...shared} /> : <PagesPreview pages={v.pages} w={v.w} h={v.h} max={roll ? 1.3 : 1.1} />}</div>
        </Grid.Col>
      </Grid>
      <Modal opened={leave} onClose={() => setLeave(false)} title="Leave without saving?" centered><Text size="sm" mb="md">Your changes to this template are not saved yet.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={() => setLeave(false)}>Keep editing</Button><Button color="red" onClick={() => { write(slot, null); close() }}>Leave without saving</Button></Group></Modal>
      <Modal opened={plain} onClose={() => setPlain(false)} title="Go back to the automatic arrangement?" centered><Text size="sm" mb="md">The boxes you placed by hand are removed from this template. Paper, colours and columns stay. You can still undo this until you leave this page.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={() => setPlain(false)}>Keep my boxes</Button><Button onClick={() => { set({ header: null, footer: null }); setPicked(null); setMode('look'); setPlain(false) }}>Use automatic</Button></Group></Modal>
    </>
  )
}

function Options({ d, set, setPage, data, roll, report, byHand, extra }: { d: Design; set: (p: Partial<Design>) => void; setPage: (p: Partial<Design>) => void; data: Col[]; roll: boolean; report: boolean; byHand: boolean; extra: boolean }) {
  const no = byHand ? 'This page is arranged by hand, so change this under "Drag and drop".' : undefined
  return (
    <Tabs defaultValue="look" keepMounted={false}>
      <Tabs.List grow mb="md"><Tabs.Tab value="look">Look</Tabs.Tab><Tabs.Tab value="columns">Columns</Tabs.Tab><Tabs.Tab value="words">Words</Tabs.Tab></Tabs.List>
      <Tabs.Panel value="look"><Stack gap="sm">
        <Group grow><Select label="Paper" allowDeselect={false} value={d.paper} onChange={v => setPage({ paper: v as Design['paper'] })} data={roll ? [{ value: '80mm', label: '80 mm roll' }, { value: '58mm', label: '58 mm roll' }] : ['A4', 'A5', 'Letter']} />
          {!roll && <Select label="Direction" allowDeselect={false} value={d.orientation} onChange={v => setPage({ orientation: v as Design['orientation'] })} data={[{ value: 'portrait', label: 'Upright' }, { value: 'landscape', label: 'Sideways' }]} />}</Group>
        <Group grow><NumberInput label="Margin (mm)" min={0} max={roll ? 10 : 40} clampBehavior="blur" value={d.margin} onChange={v => typeof v === 'number' && v >= 0 && v <= (roll ? 10 : 40) && setPage({ margin: v })} /><NumberInput label="Text size" min={6} max={16} step={0.5} clampBehavior="blur" value={d.size} onChange={v => typeof v === 'number' && v >= 6 && v <= 16 && set({ size: v })} /></Group>
        <Group grow><Select label="Font" allowDeselect={false} value={d.font} onChange={v => set({ font: v as Design['font'] })} data={[{ value: 'sans', label: 'Modern (Arial)' }, { value: 'serif', label: 'Classic (Georgia)' }, { value: 'mono', label: 'Typewriter (Courier)' }]} /><ColorInput label="Colour" value={d.color} swatches={SWATCHES} format="hex" onChange={v => /^#[0-9a-f]{6}$/i.test(v) && set({ color: v })} /></Group>
        {!roll && <Select label="Table style" allowDeselect={false} value={d.table} onChange={v => set({ table: v as Design['table'] })} data={[{ value: 'lines', label: 'Thin lines' }, { value: 'grid', label: 'Full grid' }, { value: 'striped', label: 'Coloured heading, striped' }, { value: 'plain', label: 'Plain' }]} />}
        <Switch label="Letterhead" description={no ?? 'Logo and company details at the top'} disabled={byHand} checked={d.letterhead} onChange={e => set({ letterhead: e.currentTarget.checked })} mt={4} />
        {!roll && <Switch label="Page numbers" checked={d.page_numbers} onChange={e => set({ page_numbers: e.currentTarget.checked })} />}
        {!roll && <Switch label="When and by whom it was printed" checked={d.printed_at} onChange={e => set({ printed_at: e.currentTarget.checked })} />}
        {extra && <Switch label="Second table" description="Payment history, or the invoices a credit note was used for" checked={d.extra} onChange={e => set({ extra: e.currentTarget.checked })} />}
        {report && <Switch label="Leave out lines without any amount" description="The page says how many were left out. Totals stay the same." checked={d.hide_zero} onChange={e => set({ hide_zero: e.currentTarget.checked })} />}
      </Stack></Tabs.Panel>
      <Tabs.Panel value="columns">{data.length ? <Columns d={d} set={set} cols={data} roll={roll} report={report} /> : <Text size="sm" c="dimmed">This document has no table.</Text>}</Tabs.Panel>
      <Tabs.Panel value="words"><Stack gap="sm">
        <TextInput label="Title" placeholder="The usual title" maxLength={120} value={d.title} onChange={e => set({ title: e.currentTarget.value })} />
        <Textarea label="Notes" description={no ?? 'Printed under the table, for example payment terms or bank details'} disabled={byHand} autosize minRows={3} maxLength={2000} value={d.notes} onChange={e => set({ notes: e.currentTarget.value })} />
        {!roll && <div><Text size="sm" fw={500}>Signature lines</Text><Text size="xs" c="dimmed" mb={6}>{no ?? 'Up to four, for example Prepared by and Approved by'}</Text>
          <Stack gap={6}>{d.signatures.map((x, i) => <Group key={i} gap={6} wrap="nowrap"><TextInput style={{ flex: 1 }} size="xs" disabled={byHand} maxLength={60} value={x} aria-label={`Signature ${i + 1}`} onChange={e => set({ signatures: d.signatures.map((y, k) => k === i ? e.currentTarget.value : y) })} />
            <ActionIcon variant="subtle" color="red" disabled={byHand} onClick={() => set({ signatures: d.signatures.filter((_, k) => k !== i) })} aria-label={`Remove signature ${i + 1}`}><IconX size={16} /></ActionIcon></Group>)}</Stack>
          {d.signatures.length < 4 && <Button mt={6} size="xs" variant="light" disabled={byHand} leftSection={<IconPlus size={14} />} onClick={() => set({ signatures: [...d.signatures, ['Prepared by', 'Checked by', 'Approved by', 'Received by'][d.signatures.length]] })}>Add a signature line</Button>}</div>}
      </Stack></Tabs.Panel>
    </Tabs>
  )
}

function Columns({ d, set, cols, roll, report }: { d: Design; set: (p: Partial<Design>) => void; cols: Col[]; roll: boolean; report: boolean }) {
  const unique = cols.filter((c, i) => cols.findIndex(x => choiceKey(x) === choiceKey(c)) === i); const by = new Map(unique.map(c => [choiceKey(c), c]))
  const list: ColumnChoice[] = [...d.columns.filter(c => by.has(c.key)), ...unique.filter(c => !d.columns.some(x => x.key === choiceKey(c))).map(c => ({ key: choiceKey(c), label: null, show: !c.off, w: null }))]
  const change = (i: number, p: Partial<ColumnChoice>) => set({ columns: list.map((c, k) => k === i ? { ...c, ...p } : c) })
  const move = (i: number, by: number) => { const l = [...list]; const [c] = l.splice(i, 1); l.splice(i + by, 0, c); set({ columns: l }) }
  const shown = list.filter(c => c.show).length
  return <Stack gap={6}>
    <Text size="xs" c="dimmed">Tick what to print, rename the headings and put them in order. Leave the width empty to fit automatically.{report ? ' If you leave out a column with figures, the page says so.' : ''}</Text>
    {list.map((c, i) => { const col = by.get(c.key)!; const name = col.group ? 'One column per location' : col.label; return (
      <Group key={c.key} gap={6} wrap="nowrap">
        <Checkbox checked={c.show} disabled={c.show && shown === 1} onChange={e => change(i, { show: e.currentTarget.checked })} aria-label={`Print ${name}`} />
        <TextInput size="xs" style={{ flex: 1 }} placeholder={name} value={c.label ?? ''} disabled={!!col.group || !c.show || roll} maxLength={60} onChange={e => change(i, { label: e.currentTarget.value || null })} aria-label={`Heading for ${name}`} />
        <NumberInput size="xs" w={66} placeholder="auto" hideControls min={5} max={200} disabled={!c.show} clampBehavior="blur" value={c.w ?? ''} onChange={v => (v === '' || (typeof v === 'number' && v >= 5 && v <= 200)) && change(i, { w: v === '' ? null : v as number })} aria-label={`Width of ${name} in mm`} />
        <ActionIcon size="sm" variant="subtle" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${name} up`}><IconArrowUp size={14} /></ActionIcon>
        <ActionIcon size="sm" variant="subtle" disabled={i === list.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${name} down`}><IconArrowDown size={14} /></ActionIcon>
      </Group>) })}
    {!!d.columns.length && <Button size="xs" variant="subtle" onClick={() => set({ columns: [] })}>Back to the usual columns</Button>}
  </Stack>
}
