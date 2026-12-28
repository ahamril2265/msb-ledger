import { useEffect, useState } from 'react'
import { Alert, Badge, Button, Group, Modal, Paper, Select, Stack, Switch, Table, Text, TextInput, Title } from '@mantine/core'
import { IconPlus, IconTrash, IconUserCheck } from '@tabler/icons-react'
import { api, ok } from '../api'
import { useApp } from '../app-context'
import LoginSheet, { type NewLogin } from '../components/LoginSheet'

interface User { id: number; username: string; full_name: string; role: string; active: boolean; mfa_on: boolean; mfa_waived?: boolean; can_delete?: boolean }
interface Data { users: User[]; roles: Record<string, string>; portals: Record<string, string[]> }
const PAGE_NAME: Record<string, string> = { admin: 'Office (/admin)', sales: 'Field sales (/sales)', pos: 'POS till (/pos)' }
const ROLE_ABOUT: Record<string, string> = {
  admin: 'Everything, including logins, backup and company setup.',
  bookkeeper: 'All accounting, sales, stock and reports.',
  sales: 'Quotations, orders, invoices, cash sales, receipts.',
  store: 'Stock, goods received, deliveries, purchase orders.',
  field_sales: 'Phone page: check stock and prices, submit orders for approval.',
  cashier: 'POS till only: sell, take payment, open and close the counter.',
}
const roleColor: Record<string, string> = { admin: 'red', bookkeeper: 'violet', sales: 'blue', store: 'teal', field_sales: 'orange', cashier: 'cyan' }

/** Owner only: create employee logins, change their role, reset passwords, switch logins off. */
export default function Users() {
  const { me, tick } = useApp()
  const [d, setD] = useState<Data | null>(null); const [edit, setEdit] = useState<(User & { reset?: boolean; isNew?: boolean }) | null>(null)
  const [given, setGiven] = useState<NewLogin | null>(null)
  const [busy, setBusy] = useState(false); const [err, setErr] = useState('')
  const load = () => api<Data>('/users').then(setD)
  useEffect(() => { load() }, [tick])
  if (!d) return null
  const roles = Object.entries(d.roles).filter(([value]) => value !== 'admin' || edit?.role === 'admin').map(([value, label]) => ({ value, label }))      // one owner per company
  const open = (u?: User) => { setErr(''); setEdit(u ? { ...u } : { id: 0, username: '', full_name: '', role: 'sales', active: true, mfa_on: false, isNew: true }) }
  const save = async () => {
    const e = edit!
    if (e.isNew && !/^[a-z0-9._-]{3,30}$/.test(e.username.trim().toLowerCase())) return setErr('Username: 3 to 30 letters, digits, dots, dashes or underscores, no spaces.')
    setBusy(true)
    try {
      const r = e.isNew ? await api('/users', { body: { username: e.username.trim().toLowerCase(), full_name: e.full_name, role: e.role } })
        : await api(`/users/${e.id}`, { method: 'PUT', body: { full_name: e.full_name, role: e.role, active: e.active, reset_password: !!e.reset } })
      setGiven(r.login ?? null)
      ok(e.isNew ? `Login ${e.username.trim().toLowerCase()} created` : 'Saved'); setEdit(null); load()
    } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  const resetMfa = async () => {
    setBusy(true); setErr('')
    try { await api(`/users/${edit!.id}/mfa-reset`, { method: 'POST' }); ok(`Two-step sign-in reset for ${edit!.username}`); setEdit(null); load() } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!window.confirm(`Delete the login ${edit!.username} (${edit!.full_name})? This can't be undone.`)) return
    setBusy(true); setErr('')
    try { await api(`/users/${edit!.id}`, { method: 'DELETE', quiet: true }); ok(`Login ${edit!.username} deleted`); setEdit(null); load() } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  const self = edit && edit.id === me!.user.id
  return (
    <>
      <Group justify="space-between" mb="md"><div><Title order={2}>Users & logins</Title>
        <Text c="dimmed" size="sm">Create a login for each employee. The role decides which page they use and what they can do. Each company has one owner: you.</Text></div>
        <Button leftSection={<IconPlus size={16} />} onClick={() => open()}>New login</Button></Group>
      <Paper withBorder radius="md">
        <Table.ScrollContainer minWidth={760}>
          <Table highlightOnHover verticalSpacing="sm">
            <Table.Thead><Table.Tr><Table.Th>Name</Table.Th><Table.Th>Username</Table.Th><Table.Th>Role</Table.Th><Table.Th>Signs in at</Table.Th><Table.Th>Two-step</Table.Th><Table.Th>Status</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.users.map(u => (
              <Table.Tr key={u.id} className="clickable" onClick={() => open(u)} style={{ opacity: u.active ? 1 : 0.55 }}>
                <Table.Td><Text fw={600}>{u.full_name}{u.id === me!.user.id && <Text span c="dimmed" size="sm"> (you)</Text>}</Text></Table.Td>
                <Table.Td>{u.username}</Table.Td>
                <Table.Td><Badge variant="light" color={roleColor[u.role]} style={{ overflow: "visible" }}>{d.roles[u.role]}</Badge></Table.Td>
                <Table.Td><Text size="sm">{d.portals[u.role]?.map(p => '/' + p).join(', ')}</Text></Table.Td>
                <Table.Td>{u.mfa_on ? <Badge color="teal" variant="light">On</Badge> : <Badge color={u.role === 'admin' ? 'orange' : 'gray'} variant="light">{u.role === 'admin' && !u.mfa_waived ? 'At next sign-in' : 'Off'}</Badge>}</Table.Td>
                <Table.Td>{u.active ? <Badge color="teal" variant="light">Active</Badge> : <Badge color="gray" variant="light">Switched off</Badge>}</Table.Td>
              </Table.Tr>))}</Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Paper>
      <Text size="xs" c="dimmed" mt="xs">Switched-off logins can't sign in, and anyone signed in with one is signed out at their next click. Their past documents keep their name. A login that has made no records yet can also be deleted.</Text>

      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.isNew ? 'New login' : `Edit ${edit?.username}`}>
        {edit && <Stack>
          <TextInput label="Full name" required value={edit.full_name} onChange={e => setEdit({ ...edit, full_name: e.currentTarget.value })} data-autofocus />
          {edit.isNew && <TextInput label="Username" required description="What they type to sign in. No spaces." value={edit.username} onChange={e => setEdit({ ...edit, username: e.currentTarget.value })} autoComplete="off" />}
          <Select label="Role" data={roles} value={edit.role} onChange={v => setEdit({ ...edit, role: v! })} allowDeselect={false} disabled={!!self}
            description={`${ROLE_ABOUT[edit.role]} Signs in at ${d.portals[edit.role]?.map(p => PAGE_NAME[p]).join(', ')}.`} />
          {edit.isNew && <Text size="sm" c="dimmed">They get a temporary password, shown to you once. At their first sign-in they choose their own, so only they know it.</Text>}
          {!edit.isNew && !self && <Switch label="Give a new temporary password" checked={!!edit.reset} onChange={e => setEdit({ ...edit, reset: e.currentTarget.checked })}
            description="If they forgot theirs. It is shown to you once, and they are signed out everywhere." />}
          {!edit.isNew && <Switch label="Login active" checked={edit.active} disabled={!!self} onChange={e => setEdit({ ...edit, active: e.currentTarget.checked })}
            description={self ? "You can't switch off your own login." : edit.can_delete ? 'Switch off when someone leaves. Nothing is deleted.' : 'Switch off when someone leaves. This login has made records, so it can be switched off but not deleted.'} />}
          {!edit.isNew && !self && edit.mfa_on && <Group justify="space-between" wrap="nowrap"><Text size="sm" c="dimmed">Lost their phone and recovery codes? Check it is really them, then reset.</Text>
            <Button variant="light" color="orange" size="xs" loading={busy} onClick={resetMfa}>Reset two-step sign-in</Button></Group>}
          {self && <Alert color="gray" variant="light" icon={<IconUserCheck size={18} />}>This is your own login. Change your password from the menu under your name.</Alert>}
          {err && <Alert color="red">{err}</Alert>}
          <Group justify="space-between">
            {edit.can_delete ? <Button variant="subtle" color="red" leftSection={<IconTrash size={16} />} disabled={busy} onClick={remove}>Delete login</Button> : <span />}
            <Group><Button variant="default" onClick={() => setEdit(null)}>Cancel</Button><Button loading={busy} onClick={save}>{edit.isNew ? 'Create login' : 'Save'}</Button></Group>
          </Group>
        </Stack>}
      </Modal>
      <Modal opened={!!given} onClose={() => setGiven(null)} title="Give them this login" size="lg" closeOnClickOutside={false}>
        {given && <LoginSheet logins={[given]} />}
      </Modal>
    </>
  )
}
