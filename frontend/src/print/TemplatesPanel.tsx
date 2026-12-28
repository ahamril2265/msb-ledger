import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ActionIcon, Button, Group, Loader, Modal, Paper, Select, Stack, Table, Text } from '@mantine/core'
import { IconCopy, IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { api, ok } from '../api'
import LetterheadForm from './LetterheadForm'
import { usePrintSetup } from './setup'
import { KINDS, kindLabel, type Group as KindGroup, type Template } from './types'

/** Settings → Templates (owner only). */
export default function TemplatesPanel({ company }: { company: string }) {
  const nav = useNavigate(); const { setup, load } = usePrintSetup(company); const [gone, setGone] = useState<Template | null>(null); const [busy, setBusy] = useState(false)
  if (!setup) return <Loader />
  const setDefault = async (kind: string, id: string | null) => { try { await api('/print/default', { method: 'POST', body: { kind, id: id && id !== '0' ? Number(id) : null } }); ok('Default changed') } catch { /* shown already */ } load() }
  const drop = async () => { setBusy(true); try { await api(`/print/templates/${gone!.id}`, { method: 'DELETE' }); ok(`"${gone!.name}" deleted`); setGone(null) } catch { /* shown already */ } finally { setBusy(false); load() } }
  const groups = [...new Set(KINDS.map(k => k.group))] as KindGroup[]
  return (
    <Stack>
      <LetterheadForm setup={setup} onSaved={load} />
      {groups.map(g => <Paper key={g} withBorder radius="md" p="md">
        <Text fw={700}>{g}</Text>{g === 'Reports' && <Text size="sm" c="dimmed">A template changes how something looks, never its figures. Anyone who can print can pick another template while printing.</Text>}
        <Table.ScrollContainer minWidth={720}><Table verticalSpacing={6} mt="xs" layout="fixed">
          <Table.Thead><Table.Tr><Table.Th w="26%">Name</Table.Th><Table.Th w={230}>Prints with</Table.Th><Table.Th>Your templates</Table.Th><Table.Th w={160} /></Table.Tr></Table.Thead>
          <Table.Tbody>{KINDS.filter(k => k.group === g).map(k => { const mine = setup.templates.filter(t => t.kind === k.key); return (
            <Table.Tr key={k.key}><Table.Td>{k.label}</Table.Td>
              <Table.Td><Select size="xs" allowDeselect={false} disabled={!mine.length} aria-label={`${k.label} prints with`} value={String(mine.find(t => t.is_default)?.id ?? 0)} onChange={v => setDefault(k.key, v)} data={[{ value: '0', label: 'Standard' }, ...mine.map(t => ({ value: String(t.id), label: t.name }))]} /></Table.Td>
              <Table.Td>{mine.length ? <Stack gap={2}>{mine.map(t => <Group key={t.id} gap={4} wrap="nowrap"><Text size="sm" truncate style={{ flex: 1 }}>{t.name}</Text>
                <ActionIcon variant="subtle" onClick={() => nav(`/settings/template/${t.id}`)} aria-label={`Edit ${t.name}`} title="Edit"><IconPencil size={16} /></ActionIcon>
                <ActionIcon variant="subtle" onClick={() => nav(`/settings/template/new?kind=${k.key}&from=${t.id}`)} aria-label={`Copy ${t.name}`} title="Make a copy"><IconCopy size={16} /></ActionIcon>
                <ActionIcon variant="subtle" color="red" onClick={() => setGone(t)} aria-label={`Delete ${t.name}`} title="Delete"><IconTrash size={16} /></ActionIcon></Group>)}</Stack> : <Text size="sm" c="dimmed">None yet</Text>}</Table.Td>
              <Table.Td ta="right"><Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => nav(`/settings/template/new?kind=${k.key}`)}>New template</Button></Table.Td></Table.Tr>) })}</Table.Tbody>
        </Table></Table.ScrollContainer>
      </Paper>)}
      <Modal opened={!!gone} onClose={() => setGone(null)} title={`Delete "${gone?.name}"?`} centered>
        <Text size="sm" mb="md">{gone?.is_default ? `${kindLabel(gone.kind)} will print with the Standard look again.` : 'Nothing that was printed before changes.'} This cannot be undone.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={() => setGone(null)}>Keep it</Button><Button color="red" loading={busy} onClick={drop}>Delete template</Button></Group>
      </Modal>
    </Stack>
  )
}
