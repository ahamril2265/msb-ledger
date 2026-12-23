import { useState } from 'react'
import { Button, Group, Modal, PasswordInput, Stack } from '@mantine/core'
import { api, ok, MIN_PASSWORD, PASSWORD_HINT } from '../api'

/** Anyone signed in can change their own password (they must know the current one). */
export default function ChangePassword({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  return <Modal opened={opened} onClose={onClose} title="Change my password">{opened && <PasswordForm onDone={onClose} onCancel={onClose} />}</Modal>
}

export function PasswordForm({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const [f, setF] = useState({ current: '', new: '', again: '' }); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const save = async () => {
    if (f.new.length < MIN_PASSWORD) return setErr(PASSWORD_HINT)
    if (f.new !== f.again) return setErr('The two new passwords are different.')
    setBusy(true)
    try {
      await api('/me/password', { method: 'PUT', body: { current: f.current, new: f.new }, quiet: true })
      ok('Password changed. Any other place you were signed in has been signed out.'); onDone()
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
      <Stack>
        <PasswordInput label="Current password" value={f.current} onChange={e => setF({ ...f, current: e.currentTarget.value })} autoComplete="current-password" data-autofocus />
        <PasswordInput label="New password" description={PASSWORD_HINT} value={f.new} onChange={e => { setF({ ...f, new: e.currentTarget.value }); setErr('') }} autoComplete="new-password" />
        <PasswordInput label="New password again" value={f.again} onChange={e => { setF({ ...f, again: e.currentTarget.value }); setErr('') }} autoComplete="new-password" error={err || undefined} />
        <Group justify="flex-end">{onCancel && <Button variant="default" onClick={onCancel}>Cancel</Button>}<Button loading={busy} onClick={save}>Change password</Button></Group>
      </Stack>
  )
}
