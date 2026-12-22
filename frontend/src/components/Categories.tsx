import { useEffect, useState } from 'react'
import { ActionIcon, Alert, Button, Group, Modal, Select, Stack, Table, Text, TextInput } from '@mantine/core'
import { IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { api, ok } from '../api'

/** The company's product categories (the list item forms choose from). Anyone who maintains stock can add, rename and remove. */
export function CategoryManager({ opened, onClose, onChanged }: { opened: boolean; onClose: () => void; onChanged?: () => void }) {
  const [rows, setRows] = useState<any[]>([]); const [name, setName] = useState(''); const [err, setErr] = useState(''); const [ren, setRen] = useState<any>(null)
  const load = () => api('/item-categories').then(setRows)
  useEffect(() => { if (opened) { load(); setErr(''); setName('') } }, [opened])
  const run = async (fn: () => Promise<any>, msg: string) => { setErr(''); try { await fn(); ok(msg); await load(); onChanged?.() } catch (e: any) { setErr(e.message) } }
  return (
    <Modal opened={opened} onClose={onClose} title="Product categories" size="md">
      <Stack>
        <Text size="sm" c="dimmed">Every item belongs to one of these. Renaming a category renames it on all its items; a category can only be removed when it has no items.</Text>
        <Group align="flex-end"><TextInput style={{ flex: 1 }} label="New category" placeholder="e.g. CARRY BAG" value={name} onChange={e => setName(e.currentTarget.value)}
          onKeyDown={e => { if (e.key === 'Enter' && name.trim()) run(() => api('/item-categories', { body: { name }, quiet: true }), `Category ${name.trim()} added`).then(() => setName('')) }} />
          <Button leftSection={<IconPlus size={16} />} disabled={!name.trim()} onClick={() => run(() => api('/item-categories', { body: { name }, quiet: true }), `Category ${name.trim()} added`).then(() => setName(''))}>Add</Button></Group>
        {err && <Alert color="red" variant="light" p="xs">{err}</Alert>}
        <Table verticalSpacing={4} fz="sm"><Table.Tbody>
          {rows.map(r => <Table.Tr key={r.id}>
            <Table.Td>{ren?.id === r.id ? <TextInput size="xs" value={ren.name} onChange={e => setRen({ ...ren, name: e.currentTarget.value })} data-autofocus
              onKeyDown={e => { if (e.key === 'Enter') run(() => api(`/item-categories/${r.id}`, { method: 'PUT', body: { name: ren.name }, quiet: true }), 'Category renamed').then(() => setRen(null)) }} /> : <Text fw={600}>{r.name}</Text>}</Table.Td>
            <Table.Td c="dimmed" w={90}>{r.items} item{r.items === 1 ? '' : 's'}</Table.Td>
            <Table.Td w={80}><Group gap={0} justify="flex-end" wrap="nowrap">
              {ren?.id === r.id ? <Button size="compact-xs" onClick={() => run(() => api(`/item-categories/${r.id}`, { method: 'PUT', body: { name: ren.name }, quiet: true }), 'Category renamed').then(() => setRen(null))}>Save</Button>
                : <ActionIcon variant="subtle" aria-label={`Rename ${r.name}`} onClick={() => setRen({ id: r.id, name: r.name })}><IconPencil size={16} /></ActionIcon>}
              <ActionIcon variant="subtle" color="red" disabled={r.items > 0} aria-label={`Remove ${r.name}`} onClick={() => run(() => api(`/item-categories/${r.id}`, { method: 'DELETE', quiet: true }), `Category ${r.name} removed`)}><IconTrash size={16} /></ActionIcon>
            </Group></Table.Td></Table.Tr>)}
          {!rows.length && <Table.Tr><Table.Td><Text c="dimmed" size="sm">No categories yet. Add your first one above.</Text></Table.Td></Table.Tr>}
        </Table.Tbody></Table>
      </Stack>
    </Modal>
  )
}

/** Dropdown of the company's categories, with a link to manage the list. */
export function CategorySelect({ value, onChange }: { value: string | null; onChange: (v: string | null) => void }) {
  const [rows, setRows] = useState<any[]>([]); const [open, setOpen] = useState(false)
  const load = () => api('/item-categories').then(setRows)
  useEffect(() => { load() }, [])
  return <>
    <Select label="Category" placeholder="Choose a category" searchable clearable nothingFoundMessage="Not in the list. Use Manage categories." data={rows.map(r => r.name)} value={value || null}
      onChange={onChange} description={<Text span size="xs" c="blue" style={{ cursor: 'pointer' }} onClick={() => setOpen(true)}>Manage categories</Text>} />
    <CategoryManager opened={open} onClose={() => setOpen(false)} onChanged={load} />
  </>
}
