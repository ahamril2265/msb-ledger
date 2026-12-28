import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Anchor, Button, Checkbox, FileButton, Grid, Group, NumberInput, Paper, SegmentedControl, Stack, Text, TextInput, Textarea } from '@mantine/core'
import { IconPhoto } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'
import { api, ok } from '../api'
import { useApp } from '../app-context'
import { PagesPreview, usePages, type Job } from './Sheet'
import { defaultTitle, designFor } from './setup'
import { sampleData } from './data'
import type { Letterhead, PrintSetup } from './types'

const MOST = 290_000
/** Shrinks a picture and stores it as PNG (or JPEG when that is much smaller), whatever it was before. */
async function toLogo(file: File): Promise<string> {
  let img: ImageBitmap
  try { img = await createImageBitmap(file) } catch { throw new Error('This file could not be read as a picture. Use a PNG or JPEG.') }
  for (const most of [900, 600, 400]) {
    const k = Math.min(1, most / Math.max(img.width, img.height)); const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k)); const g = c.getContext('2d')!
    g.drawImage(img, 0, 0, c.width, c.height)
    const png = c.toDataURL('image/png'); if (png.length * 0.75 < MOST) return png
    g.globalCompositeOperation = 'destination-over'; g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height)
    const jpg = c.toDataURL('image/jpeg', 0.9); if (jpg.length * 0.75 < MOST) return jpg
  }
  throw new Error('This picture is too large. Use a simpler or smaller one.')
}

/** Settings → Templates: the logo and details on top of everything printed. */
export default function LetterheadForm({ setup, onSaved }: { setup: PrintSetup; onSaved: () => void }) {
  const { me } = useApp(); const nav = useNavigate(); const [v, setV] = useState<Letterhead>(setup.letterhead); const [busy, setBusy] = useState(false); const [show, setShow] = useState<'IV' | 'RECEIPT'>('IV'); const reset = useRef<() => void>(null)
  const saved = JSON.stringify(setup.letterhead); const dirty = JSON.stringify(v) !== saved
  useEffect(() => { setV(setup.letterhead) }, [saved])
  const set = (p: Partial<Letterhead>) => setV(x => ({ ...x, ...p })); const co = setup.company
  const job = useMemo<Job>(() => ({ kind: show, design: designFor(setup, show, null).design, data: sampleData(show, defaultTitle(show), { symbol: co.currency_symbol, all: false, user: me!.user.full_name, places: 1 }), setup: { company: co, letterhead: v }, user: me!.user.full_name }), [show, v, setup])
  const s = usePages(job)
  const pick = async (f: File | null) => { reset.current?.(); if (f) try { set({ logo: await toLogo(f) }) } catch (e: any) { notifications.show({ color: 'red', message: e.message }) } }
  const save = async () => { setBusy(true); try { await api('/print/letterhead', { method: 'PUT', body: v }); ok('Letterhead saved'); onSaved() } catch { /* shown already */ } finally { setBusy(false) } }
  const lines: [keyof Letterhead, string, string | null | undefined][] = [['show_address', 'Address', co.address1 || co.city], ['show_reg_no', 'Registration number', co.reg_no], ['show_tax_no', 'Tax number', co.tax_no], ['show_phone', 'Phone', co.phone], ['show_email', 'Email', co.email], ['show_website', 'Website', co.website]]
  const missing = lines.filter(([k, , val]) => v[k] && !val).map(l => l[1].toLowerCase())
  return (
    <Paper withBorder radius="md" p="md">
      <Text fw={700}>Letterhead</Text><Text size="sm" c="dimmed" mb="md">Your logo and company details, on top of every printed report, document and till receipt. The logo is also on the audit pack.</Text>
      <Grid gutter="xl">
        <Grid.Col span={{ base: 12, md: 5 }}><Stack gap="sm">
          <Group align="center">
            <Paper withBorder w={150} h={76} p={6} style={{ background: '#fff', display: 'grid', placeItems: 'center' }}>{v.logo ? <img src={v.logo} alt="Your logo" style={{ maxWidth: '100%', maxHeight: 62, objectFit: 'contain' }} /> : <Text size="xs" c="gray.6">No logo yet</Text>}</Paper>
            <Stack gap={6}><FileButton onChange={pick} accept="image/png,image/jpeg,image/webp" resetRef={reset}>{p => <Button {...p} variant="light" size="xs" leftSection={<IconPhoto size={14} />}>{v.logo ? 'Change logo' : 'Add a logo'}</Button>}</FileButton>
              {v.logo && <Button variant="subtle" color="red" size="xs" onClick={() => set({ logo: null })}>Remove</Button>}</Stack>
          </Group>
          {v.logo && <NumberInput label="Logo height on paper (mm)" min={6} max={40} clampBehavior="strict" value={v.logo_height} onChange={x => typeof x === 'number' && x >= 6 && set({ logo_height: x })} w={220} />}
          <div><Text size="sm" fw={500} mb={4}>Position</Text><SegmentedControl value={v.align} onChange={x => set({ align: x as Letterhead['align'] })} data={[{ value: 'left', label: 'Left' }, { value: 'center', label: 'Centre' }, { value: 'right', label: 'Right' }]} /></div>
          <TextInput label="Line under the name" placeholder="Optional, for example Wholesale & distribution" maxLength={120} value={v.tagline} onChange={e => set({ tagline: e.currentTarget.value })} />
          <div><Text size="sm" fw={500} mb={6}>Show</Text><Group gap="md">{lines.map(([k, l]) => <Checkbox key={k} label={l} checked={v[k] as boolean} onChange={e => set({ [k]: e.currentTarget.checked })} />)}</Group></div>
          {!!missing.length && <Alert variant="light" p="xs"><Text size="sm">Not filled in yet: {missing.join(', ')}. Add {missing.length === 1 ? 'it' : 'them'} under <Anchor size="sm" onClick={() => nav('/settings')}>Company</Anchor>.</Text></Alert>}
          <Textarea label="At the bottom of every page" description="For example your bank account. Not on till receipts." autosize minRows={2} maxLength={300} value={v.footer} onChange={e => set({ footer: e.currentTarget.value })} />
          <Textarea label="Message at the end of till receipts" autosize minRows={1} maxLength={200} value={v.receipt_message} onChange={e => set({ receipt_message: e.currentTarget.value })} />
          <Checkbox label="Logo on till receipts" checked={v.receipt_logo} onChange={e => set({ receipt_logo: e.currentTarget.checked })} />
          <Group><Button onClick={save} loading={busy} disabled={!dirty}>Save letterhead</Button>{dirty && <Button variant="subtle" onClick={() => setV(setup.letterhead)}>Undo changes</Button>}</Group>
        </Stack></Grid.Col>
        <Grid.Col span={{ base: 12, md: 7 }}>
          <Group justify="space-between" mb="xs"><Text size="sm" c="dimmed">Preview with example figures</Text><SegmentedControl size="xs" value={show} onChange={x => setShow(x as any)} data={[{ value: 'IV', label: 'Invoice' }, { value: 'RECEIPT', label: 'Till receipt' }]} /></Group>
          {s.measurer}<div style={{ background: 'light-dark(#e6e9ee, #141517)', borderRadius: 8, padding: 16, maxHeight: 640, overflow: 'auto' }}><PagesPreview pages={s.pages} w={s.w} h={s.h} max={show === 'IV' ? 1 : 1.2} /></div>
        </Grid.Col>
      </Grid>
    </Paper>
  )
}
