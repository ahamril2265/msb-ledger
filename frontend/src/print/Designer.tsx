import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as PE } from 'react'
import { ActionIcon, Alert, Button, Checkbox, ColorInput, Group, Menu, NumberInput, ScrollArea, SegmentedControl, Stack, Text, TextInput, Textarea, Tooltip } from '@mantine/core'
import { IconBraces, IconCopy, IconLetterT, IconLine, IconPhoto, IconSquare, IconTrash } from '@tabler/icons-react'
import { BoxContent, FONTS, TableView, prepare, readyTable, type Job } from './Sheet'
import { fill, unknownFields } from './layout'
import { FIELD_NAMES } from './data'
import { PX, type Band, type Box, type BoxType, type Design } from './types'

export type BandKey = 'header' | 'footer'
export interface Picked { band: BandKey; id: string }
export const SWATCHES = ['#000000', '#444444', '#1f4e79', '#0b7285', '#2b8a3e', '#b42318', '#7048e8', '#e67700']
const near = (v: number, step: number) => Math.round(v / step) * step; const tidy = (v: number) => Math.round(v * 10) / 10
const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi)
const newId = () => 'b' + Math.random().toString(36).slice(2, 10)

export const changeBox = (d: Design, p: Picked, more: Partial<Box>): Design => ({ ...d, [p.band]: { ...d[p.band]!, boxes: d[p.band]!.boxes.map(b => b.id === p.id ? { ...b, ...more } : b) } })
const stretch = (band: Band): Band => ({ ...band, height: clamp(Math.max(band.height, Math.ceil(Math.max(0, ...band.boxes.map(b => b.y + b.h)))), 0, 260) })
const removeBox = (d: Design, p: Picked): Design => ({ ...d, [p.band]: { ...d[p.band]!, boxes: d[p.band]!.boxes.filter(b => b.id !== p.id) } })

interface Shared { job: Job; design: Design; picked: Picked | null; setPicked: (p: Picked | null) => void
  live: (d: Design) => void          // while dragging: shown, but not a step of its own
  commit: (d: Design) => void }      // one step that can be undone

/** The page with movable boxes above and below the table. */
export function DesignerCanvas({ job, design, picked, setPicked, live, commit }: Shared) {
  const p = useMemo(() => prepare({ ...job, design }), [job, design]); const table = useMemo(() => job.data.tables[0] ? readyTable(job.data.tables[0], design, p.room, true) : null, [job, design, p.room])
  const outer = useRef<HTMLDivElement>(null); const [width, setWidth] = useState(0); const [guides, setGuides] = useState<{ band: BandKey; x?: number; y?: number } | null>(null)
  useLayoutEffect(() => { setWidth(outer.current!.clientWidth); const o = new ResizeObserver(e => setWidth(e[0].contentRect.width)); o.observe(outer.current!); return () => o.disconnect() }, [])
  const k = clamp(width / (p.w * PX), 0.3, 1.6); const drag = useRef<{ mode: 'move' | 'right' | 'bottom' | 'corner' | 'band'; band: BandKey; id: string; sx: number; sy: number; box?: Box; height: number; design: Design; last: Design | null } | null>(null)

  const down = (e: PE, mode: 'move' | 'right' | 'bottom' | 'corner' | 'band', band: BandKey, b?: Box) => {
    if (e.button) return
    e.stopPropagation(); if (b) setPicked({ band, id: b.id })
    drag.current = { mode, band, id: b?.id ?? '', sx: e.clientX, sy: e.clientY, box: b, height: design[band]!.height, design, last: null }
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  }
  const move = (e: PE) => {
    const g = drag.current; if (!g) return
    const dx = (e.clientX - g.sx) / (PX * k), dy = (e.clientY - g.sy) / (PX * k)
    if (!g.last && Math.hypot(e.clientX - g.sx, e.clientY - g.sy) < 3) return          // a click is not a move
    const band = g.design[g.band]!
    if (g.mode === 'band') { const least = Math.max(0, ...band.boxes.map(b => b.y + b.h)); g.last = { ...g.design, [g.band]: { ...band, height: clamp(near(g.height + dy, 1), Math.ceil(least), 260) } }; live(g.last); return }
    const b = g.box!; const free = e.altKey; const snap = (v: number) => free ? tidy(v) : near(v, 1); let x = b.x, y = b.y, w = b.w, h = b.h; const hint: { band: BandKey; x?: number; y?: number } = { band: g.band }
    if (g.mode === 'move') {
      x = clamp(snap(b.x + dx), 0, Math.max(0, p.room - b.w)); y = clamp(snap(b.y + dy), 0, 260 - b.h)
      if (!free) {          // line up with the edges and middles of the other boxes and of the page
        const others = band.boxes.filter(o => o.id !== b.id); const xs = [0, p.room / 2, p.room, ...others.flatMap(o => [o.x, o.x + o.w / 2, o.x + o.w])]; const ys = others.flatMap(o => [o.y, o.y + o.h])
        for (const t of xs) { const d = [t - (b.x + dx), t - (b.x + dx + b.w / 2), t - (b.x + dx + b.w)].find(v => Math.abs(v) < 1.2); if (d !== undefined) { const at = b.x + dx + d; if (at >= 0 && at + b.w <= p.room + 0.05) { x = at; hint.x = t; break } } }
        for (const t of ys) { const d = [t - (b.y + dy), t - (b.y + dy + b.h)].find(v => Math.abs(v) < 1.2); if (d !== undefined && b.y + dy + d >= 0) { y = b.y + dy + d; hint.y = t; break } }
      }
    }
    if (g.mode === 'right' || g.mode === 'corner') w = clamp(snap(b.w + dx), 3, p.room - b.x)
    if (g.mode === 'bottom' || g.mode === 'corner') h = clamp(snap(b.h + dy), b.type === 'line' ? 0.5 : 3, 260 - b.y)
    setGuides(hint.x !== undefined || hint.y !== undefined ? hint : null)
    const next = changeBox(g.design, { band: g.band, id: b.id }, { x: tidy(x), y: tidy(y), w: tidy(w), h: tidy(h) }); g.last = { ...next, [g.band]: stretch(next[g.band]!) }; live(g.last)
  }
  const up = () => { const g = drag.current; drag.current = null; setGuides(null); if (g?.last) commit(g.last) }
  const key = (e: KeyboardEvent) => {
    if (!picked || e.ctrlKey || e.metaKey) return
    const b = design[picked.band]?.boxes.find(x => x.id === picked.id); if (!b) return
    if (e.key === 'Escape') { setPicked(null); return }
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); commit(removeBox(design, picked)); setPicked(null); return }
    const step = e.shiftKey ? 5 : 1; const d = ({ ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] } as Record<string, number[]>)[e.key]
    if (d) { e.preventDefault(); const next = changeBox(design, picked, { x: tidy(clamp(b.x + d[0], 0, Math.max(0, p.room - b.w))), y: tidy(clamp(b.y + d[1], 0, 260 - b.h)) }); commit({ ...next, [picked.band]: stretch(next[picked.band]!) }) }
  }

  const area = (key: BandKey) => {
    const band = design[key]!
    return <div className="dz-band" style={{ position: 'relative', height: band.height * PX }}>
      {band.boxes.map(b => <DesignBox key={b.id} b={b} on={picked?.band === key && picked.id === b.id} fields={p.fields} logo={job.setup.letterhead.logo} onDown={(e, m) => down(e, m, key, b)} onFocus={() => setPicked({ band: key, id: b.id })} />)}
      {guides?.band === key && guides.x !== undefined && <div className="dz-guide" style={{ left: guides.x * PX, top: 0, bottom: 0, width: 1 }} />}
      {guides?.band === key && guides.y !== undefined && <div className="dz-guide" style={{ top: guides.y * PX, left: 0, right: 0, height: 1 }} />}
      <div className="dz-edge" title="Drag to make this area taller or shorter" onPointerDown={e => down(e, 'band', key)}><span>{key === 'header' ? 'Above the table' : 'Below the table'}</span></div>
    </div>
  }
  return (
    <div ref={outer} onKeyDown={key} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
      <div className="print-paper" style={{ width: p.w * PX * k, minHeight: p.roll ? 0 : p.h * PX * k * 0.75 }} onPointerDown={() => setPicked(null)}>
        <div style={{ width: p.w * PX, zoom: k }}>
          <div style={{ padding: `${design.margin}mm`, fontFamily: FONTS[design.font], color: '#000' }}>
            {area('header')}
            {table && <div className="dz-table"><TableView t={{ ...table, rows: table.rows.slice(0, 8) }} design={design} bare={p.roll} /></div>}
            {area('footer')}
          </div>
        </div>
      </div>
    </div>
  )
}

function DesignBox({ b, on, fields, logo, onDown, onFocus }: { b: Box; on: boolean; fields: Record<string, string>; logo: string | null; onDown: (e: PE, m: 'move' | 'right' | 'bottom' | 'corner') => void; onFocus: () => void }) {
  const inner = useRef<HTMLDivElement>(null); const [over, setOver] = useState(false)
  useLayoutEffect(() => { setOver(b.type === 'text' && inner.current!.offsetHeight > b.h * PX + 2) })
  const empty = b.type === 'text' ? !fill(b.text, fields).trim() : b.type === 'logo' && !logo
  return <div role="button" tabIndex={0} aria-label={`${b.type === 'text' ? 'Text' : b.type === 'logo' ? 'Logo' : b.type === 'line' ? 'Line' : 'Frame'}: ${b.text.slice(0, 60)}`} aria-pressed={on} onFocus={onFocus} onPointerDown={e => onDown(e, 'move')}
    className={`dz-box${on ? ' on' : ''}${over ? ' over' : ''}${b.type === 'rect' ? ' frame' : ''}`} style={{ left: b.x * PX, top: b.y * PX, width: b.w * PX, height: Math.max(b.h * PX, 4) }}>
    <div ref={inner} style={b.type === 'text' ? undefined : { height: '100%' }}><BoxContent b={b} fields={fields} logo={logo} /></div>
    {empty && <span className="dz-empty">{b.type === 'logo' ? 'Logo (add it under Letterhead)' : b.text.trim() ? b.text.replace(/\|\|/g, ' ') : 'Empty text'}</span>}
    {on && <><i className="dz-h r" onPointerDown={e => onDown(e, 'right')} />{b.type !== 'line' && <><i className="dz-h b" onPointerDown={e => onDown(e, 'bottom')} /><i className="dz-h c" onPointerDown={e => onDown(e, 'corner')} /></>}</>}
  </div>
}

/** Everything that can be added, and the settings of the box that is selected. */
export function DesignerPanel({ job, design, picked, setPicked, commit, onAutomatic }: Shared & { onAutomatic: () => void }) {
  const p = useMemo(() => prepare({ ...job, design }), [job, design]); const [find, setFind] = useState(''); const b = picked && design[picked.band]?.boxes.find(x => x.id === picked.id); const caret = useRef<{ id: string; from: number; to: number } | null>(null)
  const names = Object.keys(FIELD_NAMES).filter(k => k in p.fields).filter(k => !find || `${FIELD_NAMES[k]} ${k}`.toLowerCase().includes(find.toLowerCase()))
  const add = (type: BoxType, more: Partial<Box> = {}) => {
    const band: BandKey = picked?.band ?? 'header'; const to = design[band]!; const base = b ? { x: b.x, y: Math.min(b.y + b.h + 2, 230) } : { x: 0, y: 0 }; const w = type === 'line' ? p.room : type === 'logo' ? 45 : Math.min(60, p.room)
    const box: Box = { id: newId(), type, x: tidy(Math.min(base.x, p.room - w)), y: tidy(base.y), w: tidy(w), h: type === 'line' ? 0.5 : type === 'text' ? 6 : 16, text: '', size: design.size, bold: false, italic: false, align: 'left', color: '#000000', thick: 0.3, ...more }
    commit({ ...design, [band]: stretch({ ...to, boxes: type === 'rect' ? [box, ...to.boxes] : [...to.boxes, box] }) }); setPicked({ band, id: box.id })
  }
  const set = (more: Partial<Box>) => { const d = changeBox(design, picked!, more); commit({ ...d, [picked!.band]: stretch(d[picked!.band]!) }) }
  const insert = (k: string) => {
    const at = caret.current          // into the text where the cursor was, or else as a box of its own
    if (b?.type !== 'text' || at?.id !== b.id) return add('text', { text: `{${k}}` })
    set({ text: `${b.text.slice(0, at.from)}{${k}}${b.text.slice(at.to)}` }); const next = at.from + k.length + 2; caret.current = { id: b.id, from: next, to: next }
  }
  const other: BandKey = picked?.band === 'header' ? 'footer' : 'header'
  const shift = () => { const from = design[picked!.band]!, to = design[other]!; const nb = { ...b!, id: newId(), y: 0 }; commit({ ...design, [picked!.band]: { ...from, boxes: from.boxes.filter(x => x.id !== b!.id) }, [other]: stretch({ ...to, boxes: [...to.boxes, nb] }) }); setPicked({ band: other, id: nb.id }) }
  const wrong = b?.type === 'text' ? unknownFields(b.text, p.fields) : []; const count = (design.header?.boxes.length ?? 0) + (design.footer?.boxes.length ?? 0)
  const N = ({ k, label, min, max }: { k: 'x' | 'y' | 'w' | 'h'; label: string; min: number; max: number }) => <NumberInput size="xs" label={label} value={b![k]} min={min} max={tidy(max)} step={1} decimalScale={1} clampBehavior="blur" onChange={v => typeof v === 'number' && v >= min && v <= max + 0.01 && set({ [k]: v })} />
  return (
    <Stack gap="sm">
      <Group gap={6}>
        <Button size="xs" variant="light" leftSection={<IconLetterT size={14} />} onClick={() => add('text', { text: 'New text' })} disabled={count >= 80}>Text</Button>
        <Menu position="bottom-start" shadow="md" width={300} onOpen={() => setFind('')}>
          <Menu.Target><Button size="xs" variant="light" leftSection={<IconBraces size={14} />} disabled={count >= 80}>Field</Button></Menu.Target>
          <Menu.Dropdown><TextInput size="xs" placeholder="Search" value={find} onChange={e => setFind(e.currentTarget.value)} onKeyDown={e => e.stopPropagation()} m={4} data-autofocus />
            <ScrollArea.Autosize mah={300} scrollbars="y" type="auto">{names.map(k => <Menu.Item key={k} maw={290} onClick={() => insert(k)}><Text size="sm">{FIELD_NAMES[k]}</Text><Text size="xs" c="dimmed" truncate>{p.fields[k] || '(empty here)'}</Text></Menu.Item>)}{!names.length && <Text size="sm" c="dimmed" p="xs">Nothing found.</Text>}</ScrollArea.Autosize></Menu.Dropdown>
        </Menu>
        <Tooltip label="Add your logo"><ActionIcon size={30} variant="light" onClick={() => add('logo')} aria-label="Add logo" disabled={count >= 80}><IconPhoto size={16} /></ActionIcon></Tooltip>
        <Tooltip label="Add a line"><ActionIcon size={30} variant="light" onClick={() => add('line')} aria-label="Add line" disabled={count >= 80}><IconLine size={16} /></ActionIcon></Tooltip>
        <Tooltip label="Add a frame"><ActionIcon size={30} variant="light" onClick={() => add('rect')} aria-label="Add frame" disabled={count >= 80}><IconSquare size={16} /></ActionIcon></Tooltip>
      </Group>
      {!b ? <Alert variant="light" p="sm"><Text size="sm">Click a box to change it. Drag it to move it, or drag its blue corners to resize it. The arrow keys move it by 1 mm.</Text><Text size="sm" mt={6}>The table grows with its contents, so boxes go above or below it.</Text></Alert> : <>
        <Group justify="space-between"><Text fw={600} size="sm">{b.type === 'text' ? 'Text' : b.type === 'logo' ? 'Logo' : b.type === 'line' ? 'Line' : 'Frame'}</Text>
          <Group gap={4}><Tooltip label="Make a copy"><ActionIcon variant="subtle" onClick={() => add(b.type, { ...b, id: newId(), y: Math.min(b.y + b.h + 1, 240) })} aria-label="Copy box"><IconCopy size={16} /></ActionIcon></Tooltip>
            <Tooltip label="Delete"><ActionIcon variant="subtle" color="red" onClick={() => { commit(removeBox(design, picked!)); setPicked(null) }} aria-label="Delete box"><IconTrash size={16} /></ActionIcon></Tooltip></Group></Group>
        {b.type === 'text' && <>
          <Textarea autosize onSelect={e => { caret.current = { id: b.id, from: e.currentTarget.selectionStart, to: e.currentTarget.selectionEnd } }} minRows={2} maxRows={10} maxLength={2000} value={b.text} onChange={e => set({ text: e.currentTarget.value })} aria-label="Text" description="Words in { } are filled in when printing. To add one here, click in the text and then on Field. Type || to push the rest of a line to the right." />
          {!!wrong.length && <Alert color="orange" variant="light" p="xs"><Text size="sm">There is no field called {wrong.map(w => `{${w}}`).join(', ')} here, so it prints exactly as typed.</Text></Alert>}
          <Group grow><NumberInput size="xs" label="Size" min={5} max={72} step={0.5} clampBehavior="blur" value={b.size} onChange={v => typeof v === 'number' && v >= 5 && v <= 72 && set({ size: v })} /><ColorInput size="xs" label="Colour" value={b.color} swatches={SWATCHES} format="hex" onChange={v => /^#[0-9a-f]{6}$/i.test(v) && set({ color: v })} /></Group>
          <Group><Checkbox label="Bold" checked={b.bold} onChange={e => set({ bold: e.currentTarget.checked })} /><Checkbox label="Italic" checked={b.italic} onChange={e => set({ italic: e.currentTarget.checked })} /></Group>
        </>}
        {(b.type === 'text' || b.type === 'logo') && <SegmentedControl size="xs" value={b.align} onChange={v => set({ align: v as Box['align'] })} data={[{ value: 'left', label: 'Left' }, { value: 'center', label: 'Centre' }, { value: 'right', label: 'Right' }]} />}
        {(b.type === 'line' || b.type === 'rect') && <Group grow><NumberInput size="xs" label="Thickness (mm)" min={0.1} max={5} step={0.1} decimalScale={1} clampBehavior="blur" value={b.thick} onChange={v => typeof v === 'number' && v >= 0.1 && v <= 5 && set({ thick: v })} /><ColorInput size="xs" label="Colour" value={b.color} swatches={SWATCHES} format="hex" onChange={v => /^#[0-9a-f]{6}$/i.test(v) && set({ color: v })} /></Group>}
        <Group grow gap={6}>{N({ k: 'x', label: 'From left', min: 0, max: Math.max(0, p.room - b.w) })}{N({ k: 'y', label: 'From top', min: 0, max: 260 - b.h })}{N({ k: 'w', label: 'Width', min: 3, max: p.room - b.x })}{b.type !== 'line' && N({ k: 'h', label: 'Height', min: 3, max: 260 - b.y })}</Group>
        <Text size="xs" c="dimmed">In millimetres. A text that needs more room grows when it prints and moves the boxes below it down.</Text>
        <Button size="xs" variant="default" onClick={shift}>Move to {other === 'header' ? 'above' : 'below'} the table</Button>
      </>}
      <Button size="xs" variant="subtle" color="red" onClick={onAutomatic}>Go back to the automatic arrangement</Button>
    </Stack>
  )
}
