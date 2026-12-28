import { useEffect, useState } from 'react'
import { Alert, Box, Button, Center, FileButton, Group, List, Modal, Paper, PasswordInput, Stack, Stepper, Text, ThemeIcon, Title, UnstyledButton } from '@mantine/core'
import { IconBuilding, IconBuildingPlus, IconChevronRight, IconDatabaseImport, IconDoorExit, IconFlask, IconFolderOpen, IconMap2, IconTransform } from '@tabler/icons-react'
import { api, session } from '../api'
import ThemeToggle from '../components/ThemeToggle'
import CompanySetup from './CompanySetup'
import { SignInForm } from './Login'
import LoginSheet, { type NewLogin } from '../components/LoginSheet'

const TOUR = [
  { title: 'Three pages, one system', body: 'Office (/admin) for the owner, bookkeeper, counter and store; Field sales (/sales) on a phone; POS till (/pos) for cashiers. Each has its own sign-in.' },
  { title: 'Sales', body: 'Quotation → sales order → delivery order → invoice, each made from the last in one click. Field salespeople submit orders that the owner checks, edits and approves.' },
  { title: 'Getting paid', body: 'Receive payment straight from an invoice: customer, amount and invoice are filled in. Payments are matched to invoices, and statements show the running balance.' },
  { title: 'Stock', body: 'Pack sizes, barcodes and reorder levels. Weighted-average cost is worked out on every sale, so profit is always live.' },
  { title: 'Accounting', body: "SQL Account's rules: every document posts balanced ledger entries. Journals, bank reconciliation, period lock, profit & loss, balance sheet and ageing, per company or combined." },
  { title: 'Your data', body: 'Each company has one owner, who sees only their own company. The owner creates a login for each employee under Users & logins, and can back up, restore and reset under Settings.' },
]

/** The Office page's front door, modelled on Peachtree's "Start Peachtree" window.
 *  setUp = false: a brand-new system (no logins). setUp = true: the normal start.
 *  Creating a company never asks anyone to sign in: it makes a new login for that company's owner. On a server it needs the setup code. */
export default function StartScreen({ setUp = false, codeNeeded = false }: { setUp?: boolean; codeNeeded?: boolean }) {
  const q = new URLSearchParams(window.location.search)
  const [mode, setMode] = useState<'menu' | 'create'>('menu')
  const [busy, setBusy] = useState(''); const [err, setErr] = useState('')
  // empty system on a server: nothing is offered until the setup code is right. Set-up system: only creating a company needs it.
  const [locked, setLocked] = useState(!setUp && codeNeeded); const [codeOk, setCodeOk] = useState(!codeNeeded); const [code, setCode] = useState('')
  const createNew = () => { setErr(''); if (codeOk) setMode('create'); else setLocked(true) }
  const unlock = async (e: any) => {
    e.preventDefault(); setBusy('unlock'); setErr(''); session.setSetupCode(code.trim())
    try { await api('/setup/unlock', { method: 'POST', quiet: true }); setCodeOk(true); setLocked(false); if (setUp) setMode('create') } catch (x: any) { session.setSetupCode(''); setErr(x.message) } finally { setBusy('') }
  }
  // set-up system: which sign-in is open ('open' a company or 'create' one); a fresh backup/sample load opens it straight away
  const [signIn, setSignIn] = useState<'' | 'open'>('')
  // "Open an existing company": first choose the company, then sign in to it
  const [companies, setCompanies] = useState<{ id: number; code: string; name: string }[] | null>(null)
  const [chosen, setChosen] = useState<{ id: number; name: string } | null>(null); const [listErr, setListErr] = useState('')
  const openList = async () => { setErr(''); setListErr(''); setCompanies(null); setChosen(null); setSignIn('open'); try { setCompanies(await api('/start/companies', { quiet: true })) } catch (e: any) { setListErr(e.message) } }
  useEffect(() => { if (setUp && (q.has('restored') || q.has('sample'))) openList() }, [])
  const [tour, setTour] = useState(-1); const [convert, setConvert] = useState(false)
  const [made, setMade] = useState<NewLogin[] | null>(null)          // the sample's logins, shown once
  const loaded = (q: string) => { window.location.href = '/admin/login?' + q }
  const sample = async () => {
    setBusy('sample'); setErr('')
    try { setMade((await api<{ logins: NewLogin[] }>('/setup/sample', { method: 'POST', quiet: true })).logins) } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }
  const openBackup = async (f: File | null) => {
    if (!f) return
    setBusy('open'); setErr('')
    try {
      let d: any; try { d = JSON.parse(await f.text()) } catch { throw new Error('This is not an MSB Ledger backup file.') }
      await api('/setup/restore', { body: d, quiet: true }); loaded('restored=1')
    } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }
  if (mode === 'create') return <Box p="lg">
    <CompanySetup newOwner onBack={() => setMode('menu')} /></Box>

  const Item = ({ icon: Icon, title, about, onClick, loading, disabled }: { icon: any; title: string; about: string; onClick?: () => void; loading?: boolean; disabled?: boolean }) => (
    <UnstyledButton onClick={onClick} disabled={!!busy || disabled} className={disabled ? undefined : 'clickable'} aria-disabled={disabled}
      style={{ borderRadius: 10, padding: '10px 12px', display: 'block', width: '100%', opacity: (busy && !loading) || disabled ? 0.5 : 1, cursor: disabled ? 'not-allowed' : undefined }}>
      <Group wrap="nowrap" gap="md">
        <ThemeIcon size={40} radius="md" variant="light"><Icon size={22} /></ThemeIcon>
        <div style={{ flex: 1 }}><Text fw={650}>{loading ? 'Working…' : title}</Text><Text size="sm" c="dimmed">{about}</Text></div>
        <IconChevronRight size={18} opacity={0.5} />
      </Group>
    </UnstyledButton>
  )
  return (
    <>
      <Box pos="fixed" top={12} right={12}><ThemeToggle /></Box>
      <Center mih="100vh" p="md">
        <Paper withBorder radius="lg" shadow="sm" maw={620} w="100%" style={{ overflow: 'hidden' }}>
          <Box p="lg" style={{ background: 'linear-gradient(120deg, var(--mantine-color-blue-7), var(--mantine-color-cyan-6))' }}>
            <Title order={2} c="white">Start MSB Ledger</Title>
            <Text c="white" opacity={0.9} size="sm">{setUp ? 'Office: sales, inventory and accounting' : 'Nothing is set up yet. Choose how to begin.'}</Text>
          </Box>
          {locked ? <form onSubmit={unlock}><Stack p="lg">
            {setUp && <Text size="sm">A new company gets its own owner login, so creating one needs the setup code. Without it, anyone who finds this page could create companies here.</Text>}
            <PasswordInput label="Setup code" description="Only the person who runs this server has it: it is the MSB_SETUP_CODE setting (on Vercel: Settings → Environment Variables)."
              value={code} onChange={e => setCode(e.currentTarget.value)} autoComplete="off" autoFocus />
            <Group justify="flex-end">{setUp && <Button variant="default" onClick={() => { setErr(''); setCode(''); setLocked(false) }}>Back</Button>}<Button type="submit" loading={busy === 'unlock'} disabled={!code.trim()}>Continue</Button></Group>
          </Stack></form> : <Stack gap={2} p="sm">
            {setUp
              ? <Item icon={IconFolderOpen} title="Open an existing company" about="Choose one of your companies, then sign in to it." onClick={openList} />
              : <FileButton onChange={openBackup} accept="application/json,.json">{fb =>
                  <Item icon={IconDatabaseImport} title="Open an existing company" about="Restore from an MSB Ledger backup file. Sign in with its logins afterwards." loading={busy === 'open'} onClick={fb.onClick} />}
                </FileButton>}
            <Item icon={IconBuildingPlus} title="Create a new company" onClick={createNew}
              about="Step-by-step setup: details, chart of accounts, accounting choices, then a login for its owner." />
            {setUp
              ? <Item icon={IconFlask} title="Explore a sample company" disabled about="Only while the system is completely empty, with no companies or logins." />
              : <Item icon={IconFlask} title="Explore a sample company" about="Two made-up companies with three months of activity. You get a login for every role." onClick={sample} loading={busy === 'sample'} />}
            <Item icon={IconMap2} title="Take a guided tour of MSB Ledger" about="What each part of the system does, in six short steps." onClick={() => setTour(0)} />
            <Item icon={IconTransform} title="Convert from SQL Account or Peachtree" about="Bring in customers, suppliers, items, accounts and opening balances from the old systems." onClick={() => setConvert(true)} />
            <Item icon={IconDoorExit} title="Exit MSB Ledger" about="Back to the page chooser (Office, Field sales, POS till)." onClick={() => { window.location.href = '/' }} />
          </Stack>}
          {err && <Alert color="red" m="sm" mt={0}>{err}</Alert>}
        </Paper>
      </Center>

      <Modal opened={tour >= 0} onClose={() => setTour(-1)} title="Guided tour" size="lg">
        {tour >= 0 && <Stack>
          <Stepper active={tour} onStepClick={setTour} size="xs">{TOUR.map(t => <Stepper.Step key={t.title} />)}</Stepper>
          <Title order={4}>{TOUR[tour].title}</Title><Text>{TOUR[tour].body}</Text>
          <Group justify="space-between"><Button variant="default" disabled={tour === 0} onClick={() => setTour(tour - 1)}>Back</Button>
            {tour < TOUR.length - 1 ? <Button onClick={() => setTour(tour + 1)}>Next</Button> : <Button onClick={() => { setTour(-1); setUp ? openList() : setMode('create') }}>{setUp ? 'Open my company' : 'Create my company'}</Button>}</Group>
        </Stack>}
      </Modal>

      <Modal opened={!!made} onClose={() => {}} withCloseButton={false} closeOnClickOutside={false} closeOnEscape={false} size="lg" title="Sample company loaded">
        {made && <LoginSheet logins={made} />}
        <Group justify="flex-end" mt="md"><Button onClick={() => loaded('sample=1')}>I've saved them, go to sign-in</Button></Group>
      </Modal>

      <Modal opened={convert} onClose={() => setConvert(false)} title="Convert from SQL Account or Peachtree">
        <Stack>
          <Text size="sm">Converting reads the old programs' own files: a SQL Account backup (through its Firebird database) and a Peachtree 2005 company backup (.ptb). That runs on the office PC where those files are, not on this website.</Text>
          <List size="sm" spacing={4}>
            <List.Item>On the office PC, run the importer as described in the README (<code>python setup_db.py</code>).</List.Item>
            <List.Item>It brings in customers, suppliers, items with stock, the chart of accounts and opening balances. Any imbalance in the old books goes to an Opening Balance Suspense account, never hidden.</List.Item>
            <List.Item>Then, on the office PC, <b>Settings → Download backup</b>, and here use <b>Open an existing company</b> with that file.</List.Item>
          </List>
          <Group justify="flex-end"><Button onClick={() => setConvert(false)}>OK</Button></Group>
        </Stack>
      </Modal>
      <Modal opened={!!signIn} onClose={() => { setSignIn(''); setChosen(null) }} title={chosen ? `Sign in to ${chosen.name}` : companies && !companies.length ? 'Sign in' : 'Open an existing company'}>
        {q.has('restored') && <Alert color="teal" variant="light" mb="md">Backup restored. Choose a company and sign in with a login from the backup.</Alert>}
        {q.has('sample') && <Alert color="teal" variant="light" mb="md">Sample company loaded. Choose a company and sign in as <b>owner</b> with the password you were just shown.</Alert>}
        {listErr ? <Alert color="red" variant="light"><Text size="sm" mb="xs">{listErr}</Text><Button size="xs" variant="light" onClick={openList}>Try again</Button></Alert>
        : companies && !companies.length ? <>{/* logins but no company, for example after deleting the only one: without this, nobody could sign in */}
          <Text size="sm" mb="md">There is no company yet. If you have an owner login, sign in to set one up. Otherwise close this and choose Create a new company.</Text>
          <SignInForm onSignedIn={() => { window.location.href = '/admin/' }} />
        </> : !chosen ? <>
          <Text size="sm" c="dimmed" mb="xs">Companies in MSB Ledger:</Text>
          {companies === null ? <Text size="sm" c="dimmed">Loading…</Text> :
            <Stack gap={2}>{companies.map(c => (
              <UnstyledButton key={c.id} className="clickable" onClick={() => setChosen(c)} style={{ borderRadius: 8, padding: '10px 12px' }}>
                <Group wrap="nowrap"><ThemeIcon variant="light" radius="md"><IconBuilding size={18} /></ThemeIcon>
                  <div style={{ flex: 1 }}><Text fw={600}>{c.name}</Text><Text size="xs" c="dimmed">{c.code}</Text></div><IconChevronRight size={16} opacity={0.5} /></Group>
              </UnstyledButton>))}</Stack>}
        </> : <>
          <SignInForm submitLabel={`Open ${chosen.name}`} companyId={chosen.id} onSignedIn={() => { session.setCompany(String(chosen.id)); window.location.href = '/admin/' }} />
          <Button variant="subtle" size="xs" mt="sm" onClick={() => setChosen(null)}>← Choose another company</Button>
        </>}
      </Modal>
    </>
  )
}
