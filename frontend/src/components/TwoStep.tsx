import { useEffect, useState } from 'react'
import { Alert, Box, Button, Code, Group, List, Loader, Modal, Paper, PasswordInput, SimpleGrid, Stack, Text, TextInput } from '@mantine/core'
import { IconCopy, IconPrinter, IconShieldCheck } from '@tabler/icons-react'
import { api, ok, onConfirm } from '../api'
import { useApp } from '../app-context'

/** The 6-digit code from the authenticator app (or, where allowed, a recovery code). */
export function CodeInput({ value, onChange, recovery = true, autoFocus, error, size }: { value: string; onChange: (v: string) => void; recovery?: boolean; autoFocus?: boolean; error?: string; size?: string }) {
  return <TextInput label="Code from your authenticator app" size={size} value={value} onChange={e => onChange(e.currentTarget.value)} autoComplete="one-time-code" inputMode={recovery ? 'text' : 'numeric'}
    placeholder="6 digits" autoFocus={autoFocus} data-autofocus={autoFocus || undefined} error={error} description={recovery ? 'Lost your phone? Type one of your recovery codes instead.' : undefined} />
}

/** Recovery codes, shown once. */
function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const copy = () => navigator.clipboard.writeText(codes.join('\n')).then(() => ok('Recovery codes copied'))
  return (
    <Stack>
      <Alert color="orange" variant="light" title="Save your recovery codes">If you lose your phone, each of these signs you in once instead of a code. Keep them somewhere safe, not on the same phone. They are <b>not shown again</b>.</Alert>
      <Paper withBorder p="md"><SimpleGrid cols={2} spacing="xs">{codes.map(c => <Text key={c} ff="monospace" size="sm">{c}</Text>)}</SimpleGrid></Paper>
      <Group justify="space-between">
        <Group gap="xs"><Button variant="light" size="xs" leftSection={<IconCopy size={14} />} onClick={copy}>Copy</Button><Button variant="light" size="xs" leftSection={<IconPrinter size={14} />} onClick={() => window.print()}>Print</Button></Group>
        <Button onClick={onDone}>I've saved them</Button>
      </Group>
    </Stack>
  )
}

/** Scan, type the first code, keep the recovery codes. Password: needed unless this is the owner's setup right after signing in, which can also be skipped (onSkip). */
export function TwoStepSetup({ password, onDone, onSkip }: { password?: string; onDone: () => void; onSkip?: () => Promise<void> }) {
  const [s, setS] = useState<{ secret: string; qr: { size: number; path: string } } | null>(null)
  const [code, setCode] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false); const [codes, setCodes] = useState<string[] | null>(null)
  useEffect(() => { api('/me/mfa/start', { body: { password: password ?? null }, quiet: true }).then(setS).catch(e => setErr(e.message)) }, [])
  const enable = async (e: any) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { setCodes((await api<{ recovery_codes: string[] }>('/me/mfa/enable', { body: { code }, quiet: true })).recovery_codes) } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  if (codes) return <RecoveryCodes codes={codes} onDone={onDone} />
  const skip = async () => { setBusy(true); try { await onSkip!() } catch { /* shown */ } finally { setBusy(false) } }
  const notNow = onSkip && <Button variant="default" disabled={busy} onClick={skip}>Not now</Button>
  if (!s) return err ? <Stack><Alert color="red">{err}</Alert>{notNow && <Group>{notNow}</Group>}</Stack> : <Loader />
  return (
    <form onSubmit={enable}><Stack>
      <List size="sm" spacing={4} type="ordered">
        <List.Item>Install an authenticator app on your phone, for example Google Authenticator, Microsoft Authenticator or Authy.</List.Item>
        <List.Item>In the app choose <b>Add account</b> and scan this picture.</List.Item>
        <List.Item>Type the 6-digit code the app shows.</List.Item>
      </List>
      <Group align="center" wrap="wrap">
        <Box p={18} bg="white" style={{ borderRadius: 8, lineHeight: 0 }}>
          <svg width={196} height={196} viewBox={`0 0 ${s.qr.size} ${s.qr.size}`} shapeRendering="crispEdges" role="img" aria-label="QR code for your authenticator app"><path d={s.qr.path} fill="#000" /></svg></Box>
        <div style={{ flex: 1, minWidth: 180 }}><Text size="sm" c="dimmed">Can't scan? Type this key into the app:</Text><Code display="block" mt={4} style={{ wordBreak: 'normal', whiteSpace: 'normal' }}>{s.secret.match(/.{1,4}/g)!.join(' ')}</Code></div>
      </Group>
      <CodeInput value={code} onChange={setCode} recovery={false} autoFocus error={err || undefined} />
      {onSkip && <Text size="xs" c="dimmed">If you choose <b>Not now</b>, your password alone opens everything. You can turn this on later under Settings → Security.</Text>}
      <Group justify="flex-end">{notNow}<Button type="submit" loading={busy} disabled={code.replace(/\s/g, '').length !== 6} leftSection={<IconShieldCheck size={16} />}>Turn on</Button></Group>
    </Stack></form>
  )
}

/** "Two-step sign-in" (menu under your name, and Settings → Security): turn it on, get new recovery codes, or turn it off. */
export function TwoStepModal({ opened, onClose, only }: { opened: boolean; onClose: () => void; only?: 'off' | 'codes' }) {
  const { me, reload } = useApp()
  const [password, setPassword] = useState(''); const [code, setCode] = useState(''); const [err, setErr] = useState(''); const [setup, setSetup] = useState(false); const [codes, setCodes] = useState<string[] | null>(null)
  const close = () => { setPassword(''); setCode(''); setErr(''); setSetup(false); setCodes(null); onClose(); reload() }
  const run = async (path: string, then: (r: any) => void) => { setErr(''); try { then(await api(path, { body: { password, code }, quiet: true })) } catch (e: any) { setErr(e.message) } }
  const m = me!.mfa
  return (
    <Modal opened={opened} onClose={close} title={only === 'off' ? 'Turn off two-step sign-in (2FA)' : only === 'codes' ? 'New recovery codes' : 'Two-step sign-in (2FA)'} closeOnClickOutside={false}>
      {codes ? <RecoveryCodes codes={codes} onDone={close} /> : setup ? <TwoStepSetup password={password} onDone={() => { ok('Two-step sign-in is on'); close() }} />
        : m.on ? <Stack>
          {only === 'off' ? <Alert color="orange" variant="light">Signing in will need only your password{me!.user.role === 'admin' ? ', so anyone who learns it can see, change and delete everything. Use a long password you use nowhere else' : ''}. You can turn this on again at any time.</Alert>
            : only === 'codes' ? <Text size="sm">You get ten new recovery codes, and the old ones stop working. Left now: {m.codes_left}.</Text>
            : <Text size="sm"><b>On.</b> Signing in asks for a code from your authenticator app. Recovery codes left: {m.codes_left}.</Text>}
          <PasswordInput label="Password" value={password} onChange={e => setPassword(e.currentTarget.value)} autoComplete="current-password" data-autofocus />
          <CodeInput value={code} onChange={setCode} />
          {err && <Alert color="red">{err}</Alert>}
          <Group justify="flex-end">
            {only !== 'codes' && <Button color="red" variant={only ? 'filled' : 'light'} disabled={!password || !code} onClick={() => run('/me/mfa/disable', () => { ok('Two-step sign-in is off'); close() })}>Turn off</Button>}
            {only !== 'off' && <Button disabled={!password || !code} onClick={() => run('/me/mfa/codes', r => setCodes(r.recovery_codes))}>New recovery codes</Button>}</Group>
        </Stack>
        : <form onSubmit={e => { e.preventDefault(); setSetup(true) }}><Stack>
          <Text size="sm">With this on, signing in needs your password <b>and</b> a code from an app on your phone, so a stolen password is not enough.</Text>
          <PasswordInput label="Your password" value={password} onChange={e => setPassword(e.currentTarget.value)} autoComplete="current-password" data-autofocus />
          <Group justify="flex-end"><Button type="submit" disabled={!password}>Continue</Button></Group>
        </Stack></form>}
    </Modal>
  )
}

/** The server asks to confirm who you are before backup, restore, reset, deleting a company or changing owner logins:
 *  this asks for the password (and a code, if two-step sign-in is on), then the original request is sent again. */
export function ConfirmHost() {
  const needCode = !!useApp().me?.mfa.on
  const [ask, setAsk] = useState<((yes: boolean) => void) | null>(null)
  const [password, setPassword] = useState(''); const [code, setCode] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  useEffect(() => { onConfirm(() => new Promise<boolean>(res => { setPassword(''); setCode(''); setErr(''); setAsk(() => res) })); return () => onConfirm(null) }, [])
  const end = (yes: boolean) => { ask?.(yes); setAsk(null) }
  const go = async (e: any) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await api('/me/confirm', { body: { password, code }, quiet: true }); end(true) } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  return (
    <Modal opened={!!ask} onClose={() => end(false)} title="Confirm it's you" zIndex={400} closeOnClickOutside={false}>
      <form onSubmit={go}><Stack>
        <Text size="sm">This affects the whole system, so type your password{needCode ? ' and a code' : ''} again. You won't be asked again for 5 minutes.</Text>
        <PasswordInput label="Password" value={password} onChange={e => setPassword(e.currentTarget.value)} autoComplete="current-password" data-autofocus />
        {needCode && <CodeInput value={code} onChange={setCode} />}
        {err && <Alert color="red">{err}</Alert>}
        <Group justify="flex-end"><Button variant="default" onClick={() => end(false)}>Cancel</Button><Button type="submit" loading={busy} disabled={!password || (needCode && !code)}>Confirm</Button></Group>
      </Stack></form>
    </Modal>
  )
}
