import { useState } from 'react'
import { Button, Group, Modal, PasswordInput, Stack } from '@mantine/core'
import { api, ok, session } from '../api'

/** Anyone signed in can change their own password (they must know the current one). */
export default function ChangePassword({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const [f, setF] = useState({ current: '', new: '', again: '' }); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const close = () => { setF({ current: '', new: '', again: '' }); setErr(''); onClose() }
  const save = async () => {
    if (f.new.length < 8) return setErr('At least 8 characters.')
    if (f.new !== f.again) return setErr('The two new passwords are different.')
    setBusy(true)
    try {
      const r = await api<{ token: string }>('/me/password', { method: 'PUT', body: { current: f.current, new: f.new } })
      session.setToken(r.token)                 // stay signed in here; other sessions of this login are signed out
      ok('Password changed. Any other place you were signed in has been signed out.'); close()
    } finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={close} title="Change my password">
      <Stack>
        <PasswordInput label="Current password" value={f.current} onChange={e => setF({ ...f, current: e.currentTarget.value })} autoComplete="current-password" data-autofocus />
        <PasswordInput label="New password" description="At least 8 characters." value={f.new} onChange={e => { setF({ ...f, new: e.currentTarget.value }); setErr('') }} autoComplete="new-password" />
        <PasswordInput label="New password again" value={f.again} onChange={e => { setF({ ...f, again: e.currentTarget.value }); setErr('') }} autoComplete="new-password" error={err || undefined} />
        <Group justify="flex-end"><Button variant="default" onClick={close}>Cancel</Button><Button loading={busy} onClick={save}>Change password</Button></Group>
      </Stack>
    </Modal>
  )
}
