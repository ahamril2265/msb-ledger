import { useState } from 'react'
import { Alert, Anchor, Box, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import ThemeToggle from '../components/ThemeToggle'
import { api, session, PORTAL } from '../api'

const INFO = {
  admin: { title: 'Office', sub: 'Sales, inventory and accounting' },
  sales: { title: 'Field sales', sub: 'Stock check and orders on the go' },
  pos: { title: 'POS till', sub: 'Point of sale' },
}

export default function Login() {
  const portal = PORTAL ?? 'admin'
  const info = INFO[portal]
  const [u, setU] = useState(''); const [p, setP] = useState(''); const [busy, setBusy] = useState(false); const [err, setErr] = useState('')
  const submit = async (e: any) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const r = await api('/login', { body: { username: u, password: p, portal }, quiet: true })
      session.setToken(r.token)
      window.location.href = '/' + portal + '/'
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <><Box pos="fixed" top={12} right={12}><ThemeToggle /></Box>
    <Center mih="100vh" p="md" bg={portal === 'pos' ? '#0f1b2d' : undefined}>
      <Stack w={420}>
        <Paper p="xl" radius="lg" withBorder shadow="sm" component="form" onSubmit={submit}>
          <Text size="sm" c="dimmed" fw={600} tt="uppercase">MSB Ledger</Text>
          <Title order={2} c="var(--mantine-color-blue-text)">{info.title}</Title>
          <Text c="dimmed" size="sm" mb="lg">{info.sub}</Text>
          {new URLSearchParams(window.location.search).has('restored') && <Alert color="teal" variant="light" mb="md">Backup restored. Sign in with a login from the backup.</Alert>}
          {new URLSearchParams(window.location.search).has('sample') && <Alert color="teal" variant="light" mb="md">Sample company loaded. Sign in as <b>owner</b> with password <b>demo123</b>. Change it under your name → Change my password, or reset the system from Settings when you're done exploring.</Alert>}
          <Stack>
            <TextInput label="Username" size={portal === 'admin' ? 'sm' : 'md'} value={u} onChange={e => setU(e.currentTarget.value)} autoFocus autoComplete="username" />
            <PasswordInput label="Password" size={portal === 'admin' ? 'sm' : 'md'} value={p} onChange={e => setP(e.currentTarget.value)} autoComplete="current-password" error={err || undefined} />
            <Button type="submit" loading={busy} size="md">Sign in</Button>
          </Stack>
        </Paper>
        <Anchor href="/" size="sm" ta="center" c={portal === 'pos' ? 'gray.4' : undefined}>Other pages</Anchor>
      </Stack>
    </Center></>
  )
}
