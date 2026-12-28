import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Box, Button, Group, Loader, Modal, Select, Text } from '@mantine/core'
import { IconPrinter, IconTemplate } from '@tabler/icons-react'
import { useApp } from '../app-context'
import { PagesPreview, PrintRoot, usePages, type Job } from './Sheet'
import { designFor, printPages, usePrintSetup } from './setup'
import type { PrintData } from './types'

/** Shows the pages exactly as they will print and lets people pick another template first. */
export default function PrintDialog({ kind, data, company, onClose }: { kind: string; data: PrintData; company?: string; onClose: () => void }) {
  const { me } = useApp(); const nav = useNavigate(); const { setup } = usePrintSetup(company); const [pick, setPick] = useState<string | null>(null)
  const look = useMemo(() => setup ? designFor(setup, kind, pick) : null, [setup, kind, pick])
  const job = useMemo<Job | null>(() => setup && look ? { kind, design: look.design, data, setup, user: me!.user.full_name } : null, [setup, look, data, kind, me?.user.full_name])
  const s = usePages(job); const mine = setup?.templates.filter(t => t.kind === kind) ?? []
  useEffect(() => { if (pick && pick !== '0' && setup && !mine.some(t => String(t.id) === pick)) setPick(null) }, [setup])
  const name = [data.title, data.fields.doc_no || data.fields.party_name || data.fields.period].filter(Boolean).join(' ')
  return <>
    {s.measurer}<PrintRoot pages={s.pages} w={s.w} h={s.h} />{/* outside the window, which only shows its contents a moment after it opens: too late to measure */}
    <Modal opened onClose={onClose} title={<Text fw={700}>Print {name}</Text>} size="min(1100px, 96vw)" transitionProps={{ duration: 0 }}>
      <Group align="flex-end" mb="md" justify="space-between">
        <Group align="flex-end">
          <Select label="Template" w={260} allowDeselect={false} value={look?.id ?? '0'} onChange={v => setPick(v)} disabled={!setup}
            data={[{ value: '0', label: `Standard${mine.some(t => t.is_default) ? '' : ' (default)'}` }, ...mine.map(t => ({ value: String(t.id), label: t.name + (t.is_default ? ' (default)' : '') }))]} />
          {setup?.can_edit && <Button variant="subtle" leftSection={<IconTemplate size={16} />} onClick={() => nav(look && look.id !== '0' ? `/settings/template/${look.id}` : `/settings/template/new?kind=${kind}`)}>{look && look.id !== '0' ? 'Edit this template' : 'Design your own'}</Button>}
        </Group>
        <Group><Text size="sm" c="dimmed">{s.pages ? `${s.pages.length} page${s.pages.length === 1 ? '' : 's'}` : ''}</Text>
          <Button leftSection={<IconPrinter size={16} />} disabled={!s.pages} onClick={() => printPages(name)} data-autofocus>Print or save as PDF</Button></Group>
      </Group>
      {data.stamp && <Alert color="orange" variant="light" mb="md" p="xs">This prints with "{data.stamp}" across the page, because it is {data.stamp === 'DRAFT' ? 'not posted yet' : 'cancelled'}.</Alert>}
      <Box p="md" style={{ background: 'light-dark(#e6e9ee, #141517)', borderRadius: 8, maxHeight: '68vh', overflow: 'auto' }}>{s.pages ? <PagesPreview pages={s.pages} w={s.w} h={s.h} max={1.1} /> : <Group justify="center" py="xl"><Loader /></Group>}</Box>
    </Modal>
  </>
}
