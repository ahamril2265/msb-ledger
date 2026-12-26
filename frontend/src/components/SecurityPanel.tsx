import { useState } from 'react'
import { Badge, Button, Group, Paper, Stack, Text } from '@mantine/core'
import { useApp } from '../app-context'
import ChangePassword from './ChangePassword'
import { TwoStepModal } from './TwoStep'

/** Settings → Security: how the signed-in person's own login is protected. */
export default function SecurityPanel() {
  const { me } = useApp(); const m = me!.mfa; const owner = me!.user.role === 'admin'
  const [step, setStep] = useState<null | 'on' | 'off' | 'codes'>(null); const [pw, setPw] = useState(false)
  // the window keeps its wording while it closes
  const [shown, setShown] = useState<'off' | 'codes' | undefined>(undefined)
  const open = (s: 'on' | 'off' | 'codes') => { setShown(s === 'on' ? undefined : s); setStep(s) }
  return (
    <Stack maw={760}>
      <Text size="sm" c="dimmed">These settings are for your own login, {me!.user.username}.</Text>
      <Paper withBorder radius="md" p="md">
        <Group justify="space-between" mb={6}><Text fw={700}>Two-step sign-in (2FA)</Text>
          <Badge variant="light" color={m.on ? 'teal' : owner ? 'orange' : 'gray'}>{m.on ? 'On' : 'Off'}</Badge></Group>
        <Text size="sm">{m.on ? 'Each sign-in asks for your password and a code from the authenticator app on your phone.' : 'Signing in needs only your password. With 2FA on, it also asks for a code from an app on your phone, so a stolen password is not enough.'}</Text>
        {owner && <Text size="sm" c="dimmed" mt={4}>{m.on ? 'Recommended for owners, who can see, change and delete everything.' : 'Turning it on is recommended for owners, who can see, change and delete everything. Backup, restore and reset still ask for your password again.'}</Text>}
        {m.on && <Text size="sm" c={m.codes_left < 3 ? 'orange' : 'dimmed'} mt={4}>Recovery codes left: {m.codes_left}</Text>}
        <Group mt="md">{m.on ? <><Button color="red" variant="light" onClick={() => open('off')}>Turn off</Button><Button variant="default" onClick={() => open('codes')}>New recovery codes</Button></>
          : <Button onClick={() => open('on')}>Turn on</Button>}</Group>
      </Paper>
      <Paper withBorder radius="md" p="md">
        <Text fw={700} mb={6}>Password</Text>
        <Text size="sm">Changing it signs you out everywhere else.</Text>
        <Button mt="md" variant="default" onClick={() => setPw(true)}>Change my password</Button>
      </Paper>
      <TwoStepModal opened={!!step} only={shown} onClose={() => setStep(null)} />
      <ChangePassword opened={pw} onClose={() => setPw(false)} />
    </Stack>
  )
}
