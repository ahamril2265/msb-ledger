import { useState } from 'react'
import { Alert, Box, Button, Center, FileButton, Group, List, Modal, Paper, Stack, Stepper, Text, ThemeIcon, Title, UnstyledButton } from '@mantine/core'
import { IconBuildingPlus, IconChevronRight, IconDatabaseImport, IconFlask, IconMap2, IconTransform } from '@tabler/icons-react'
import { api } from '../api'
import ThemeToggle from '../components/ThemeToggle'
import CompanySetup from './CompanySetup'

const TOUR = [
  { title: 'Three pages, one system', body: 'Office (/admin) for the owner, bookkeeper, counter and store; Field sales (/sales) on a phone; POS till (/pos) for cashiers. Each has its own sign-in.' },
  { title: 'Sales', body: 'Quotation → sales order → delivery order → invoice, each made from the last in one click. Field salespeople submit orders that the owner checks, edits and approves.' },
  { title: 'Getting paid', body: 'Receive payment straight from an invoice: customer, amount and invoice are filled in. Payments are matched to invoices, and statements show the running balance.' },
  { title: 'Stock', body: 'Pack sizes, barcodes and reorder levels. Weighted-average cost is worked out on every sale, so profit is always live.' },
  { title: 'Accounting', body: "SQL Account's rules: every document posts balanced ledger entries. Journals, bank reconciliation, period lock, profit & loss, balance sheet and ageing, per company or combined." },
  { title: 'Your data', body: 'Owner-only backup, restore and reset under Settings, and a login for each employee under Users & logins.' },
]

/** First visit to a brand-new system, modelled on Peachtree's "Start Peachtree" window. */
export default function StartScreen({ onSignedIn }: { onSignedIn: () => void }) {
  const [mode, setMode] = useState<'menu' | 'create'>('menu')
  const [busy, setBusy] = useState(''); const [err, setErr] = useState('')
  const [tour, setTour] = useState(-1); const [convert, setConvert] = useState(false)
  const loaded = (q: string) => { window.location.href = '/admin/login?' + q }
  const sample = async () => {
    setBusy('sample'); setErr('')
    try { await api('/setup/sample', { method: 'POST', quiet: true }); loaded('sample=1') } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }
  const openBackup = async (f: File | null) => {
    if (!f) return
    setBusy('open'); setErr('')
    try {
      let d: any; try { d = JSON.parse(await f.text()) } catch { throw new Error('This is not an MSB Ledger backup file.') }
      await api('/setup/restore', { body: d, quiet: true }); loaded('restored=1')
    } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }
  if (mode === 'create') return <Box p="lg"><Button variant="subtle" mb="xs" onClick={() => setMode('menu')}>← Back to start</Button><CompanySetup firstRun onSignedIn={onSignedIn} /></Box>

  const Item = ({ icon: Icon, title, about, onClick, loading }: { icon: any; title: string; about: string; onClick?: () => void; loading?: boolean }) => (
    <UnstyledButton onClick={onClick} disabled={!!busy} className="clickable" style={{ borderRadius: 10, padding: '10px 12px', display: 'block', width: '100%', opacity: busy && !loading ? 0.5 : 1 }}>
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
            <Text c="white" opacity={0.9} size="sm">Nothing is set up yet. Choose how to begin.</Text>
          </Box>
          <Stack gap={2} p="sm">
            <FileButton onChange={openBackup} accept="application/json,.json">{fb =>
              <Item icon={IconDatabaseImport} title="Open an existing company" about="Restore from an MSB Ledger backup file. Sign in with its logins afterwards." loading={busy === 'open'} onClick={fb.onClick} />}
            </FileButton>
            <Item icon={IconBuildingPlus} title="Create a new company" about="Step-by-step setup: details, chart of accounts, accounting choices, then your owner login." onClick={() => setMode('create')} />
            <Item icon={IconFlask} title="Explore a sample company" about="Two made-up companies with three months of activity. Sign in as owner, password demo123." onClick={sample} loading={busy === 'sample'} />
            <Item icon={IconMap2} title="Take a guided tour of MSB Ledger" about="What each part of the system does, in six short steps." onClick={() => setTour(0)} />
            <Item icon={IconTransform} title="Convert from SQL Account or Peachtree" about="Bring in customers, suppliers, items, accounts and opening balances from the old systems." onClick={() => setConvert(true)} />
          </Stack>
          {err && <Alert color="red" m="sm" mt={0}>{err}</Alert>}
        </Paper>
      </Center>

      <Modal opened={tour >= 0} onClose={() => setTour(-1)} title="Guided tour" size="lg">
        {tour >= 0 && <Stack>
          <Stepper active={tour} onStepClick={setTour} size="xs">{TOUR.map(t => <Stepper.Step key={t.title} />)}</Stepper>
          <Title order={4}>{TOUR[tour].title}</Title><Text>{TOUR[tour].body}</Text>
          <Group justify="space-between"><Button variant="default" disabled={tour === 0} onClick={() => setTour(tour - 1)}>Back</Button>
            {tour < TOUR.length - 1 ? <Button onClick={() => setTour(tour + 1)}>Next</Button> : <Button onClick={() => { setTour(-1); setMode('create') }}>Create my company</Button>}</Group>
        </Stack>}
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
    </>
  )
}
