import { useState } from 'react'
import { Alert, Anchor, Box, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import ThemeToggle from '../components/ThemeToggle'
import { api, PORTAL } from '../api'
import { CodeInput } from '../components/TwoStep'

const INFO = {
  admin: { title: 'Office', sub: 'Sales, inventory and accounting' },
  sales: { title: 'Field sales', sub: 'Stock check and orders on the go' },
  pos: { title: 'POS till', sub: 'Point of sale' },
}

/** Username + password form. companyId: the company they picked, which must be one this login belongs to. onSignedIn gets the signed-in user; by default it opens the page's home. */
export function SignInForm({ onSignedIn, companyId, submitLabel = 'Sign in' }: { onSignedIn?: (user: any) => void; companyId?: number; submitLabel?: string }) {
  const portal = PORTAL ?? 'admin'
  const [u, setU] = useState(''); const [p, setP] = useState(''); const [busy, setBusy] = useState(false); const [err, setErr] = useState('')
  const [needCode, setNeedCode] = useState(false); const [code, setCode] = useState('')
  const submit = async (e: any) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const r = await api('/login', { body: { username: u, password: p, portal, code: needCode ? code : null, company_id: companyId ?? null }, quiet: true })
      if (r.mfa_required) { setNeedCode(true); return }          // password right; now the code from their phone
      if (onSignedIn) onSignedIn(r.user); else window.location.href = '/' + portal + '/'
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit}>
      <Stack>
        {needCode ? <CodeInput value={code} onChange={setCode} autoFocus size={portal === 'admin' ? 'sm' : 'md'} error={err || undefined} /> : <><TextInput label="Username" size={portal === 'admin' ? 'sm' : 'md'} value={u} onChange={e => setU(e.currentTarget.value)} autoFocus data-autofocus autoComplete="username" />
        <PasswordInput label="Password" size={portal === 'admin' ? 'sm' : 'md'} value={p} onChange={e => setP(e.currentTarget.value)} autoComplete="current-password" error={err || undefined} /></>}
        <Button type="submit" loading={busy} size="md">{submitLabel}</Button>
        {needCode && <Button variant="subtle" size="xs" onClick={() => { setNeedCode(false); setCode(''); setP(''); setErr('') }}>← Back</Button>}
      </Stack>
    </form>
  )
}

export default function Login() {
  const portal = PORTAL ?? 'admin'
  const info = INFO[portal]
  return (
    <><Box pos="fixed" top={12} right={12}><ThemeToggle /></Box>
    <Center mih="100vh" p="md" bg={portal === 'pos' ? '#0f1b2d' : undefined}>
      <Stack w={420}>
        <Paper p="xl" radius="lg" withBorder shadow="sm">
          <Text size="sm" c="dimmed" fw={600} tt="uppercase">MSB Ledger</Text>
          <Title order={2} c="var(--mantine-color-blue-text)">{info.title}</Title>
          <Text c="dimmed" size="sm" mb="lg">{info.sub}</Text>
          {new URLSearchParams(window.location.search).has('restored') && <Alert color="teal" variant="light" mb="md">Backup restored. Sign in with a login from the backup.</Alert>}
          {new URLSearchParams(window.location.search).has('sample') && <Alert color="teal" variant="light" mb="md">Sample company loaded. Sign in as <b>owner</b> with the password you were just shown. Reset the system from Settings when you're done exploring.</Alert>}
          <SignInForm />
        </Paper>
        <Anchor href="/" size="sm" ta="center" c={portal === 'pos' ? 'gray.4' : undefined}>Other pages</Anchor>
      </Stack>
    </Center></>
  )
}
