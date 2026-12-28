import TemplateEditor from './print/TemplateEditor'
import { useEffect, useState } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { Box, Button, Center, Loader, Paper, Stack, Text, Title } from '@mantine/core'
import { useApp } from './app-context'
import { PORTAL, api } from './api'
import Layout from './components/Layout'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import DocList from './pages/DocList'
import DocForm from './pages/DocForm'
import DocView from './pages/DocView'
import { Approvals, ApprovalReview } from './pages/Approvals'
import { Customers, CustomerView, Suppliers } from './pages/Parties'
import { Items, ItemView, ItemForm } from './pages/Items'
import { Accounts, Ledger, BankRec, Settings } from './pages/Accounting'
import Reports from './pages/Reports'
import { FieldHome, FieldOrder, FieldMine, FieldRequest } from './pages/Field'
import Pos from './pages/Pos'
import CompanySetup from './pages/CompanySetup'
import Users from './pages/Users'
import Locations from './pages/Locations'
import StartScreen from './pages/StartScreen'
import OpenCompany from './pages/OpenCompany'
import { AuditPacks, AuditPackView } from './pages/AuditPacks'
import OpeningBalances from './pages/OpeningBalances'
import { ConfirmHost, TwoStepSetup } from './components/TwoStep'
import { PasswordForm } from './components/ChangePassword'

const ALLOWED: Record<string, string[]> = {
  admin: ['admin', 'bookkeeper', 'sales', 'store'],
  sales: ['field_sales', 'admin'],
  pos: ['cashier', 'sales', 'admin'],
}

export default function App() {
  const { me, logout, reload } = useApp()
  const portal = PORTAL ?? 'admin'
  // brand-new system (no logins yet): run the setup wizard before any sign-in; it creates the owner login at the end
  const [firstRun, setFirstRun] = useState<boolean | null>(null); const [codeNeeded, setCodeNeeded] = useState(false)
  useEffect(() => {
    fetch('/api/setup/status', { headers: { 'X-Client': 'msb-2' } }).then(r => r.json()).then(d => { setCodeNeeded(!!d.code_needed); setFirstRun(!!d.first_run) }).catch(() => setFirstRun(false))
  }, [])
  if (firstRun === null) return <Center h="100vh"><Loader /></Center>
  if (firstRun) return portal === 'admin'
    ? <StartScreen codeNeeded={codeNeeded} onSignedIn={() => setFirstRun(false)} />
    : <Center h="100vh" p="md"><Stack align="center"><Text ta="center">MSB Ledger hasn't been set up yet. Open the Office page to set up the company and the owner login.</Text>
        <Button component="a" href="/admin">Go to the Office page</Button></Stack></Center>
  // the Office page opens on the Peachtree-style start screen; the other pages go straight to their sign-in
  if (me === undefined) return <Center h="100vh"><Loader /></Center>
  if (!me) return portal === 'admin' ? <StartScreen setUp /> : <Routes><Route path="*" element={<Login />} /></Routes>
  // a temporary password (or one that is too easy to guess) only lets you choose your own; the server refuses everything else
  if (me.password_change) return (
    <Center mih="100vh" p="md"><Paper withBorder radius="lg" p="xl" maw={460} w="100%"><Title order={3}>Choose your own password</Title>
      <Text c="dimmed" size="sm" mb="md">The password you signed in with was temporary, or is too easy to guess. Choose one that only you know, then carry on.</Text>
      <PasswordForm onDone={reload} />
      <Button variant="subtle" size="xs" mt="md" onClick={logout}>Sign out</Button></Paper></Center>
  )
  // owners are asked to set up two-step sign-in first: until they do, or choose "Not now", the server refuses everything else
  if (me.mfa.setup_needed) return (
    <Center mih="100vh" p="md"><Paper withBorder radius="lg" p="xl" maw={560} w="100%"><Title order={3}>Protect your owner login</Title>
      <Text c="dimmed" size="sm" mb="md">The owner can see, change and delete everything, so it's best if signing in needs a code from your phone as well as your password.</Text>
      <TwoStepSetup onDone={reload} onSkip={async () => { await api('/me/mfa/skip', { method: 'POST' }); await reload() }} />
      <Button variant="subtle" size="xs" mt="md" onClick={logout}>Sign out</Button></Paper></Center>
  )
  if (!ALLOWED[portal].includes(me.user.role)) return (
    <Center h="100vh"><Stack align="center"><Text>{me.user.full_name} can't use this page.</Text><Button onClick={logout}>Sign in as someone else</Button></Stack></Center>
  )

  // brand-new system: the owner sets up the first company before anything else
  if (!me.companies.length) return me.user.role === 'admin' && portal === 'admin'
    ? <Box p="lg"><CompanySetup /></Box>
    : <Center h="100vh"><Stack align="center"><Text>No company has been set up yet. The owner sets it up from the Office page.</Text><Button onClick={logout}>Sign out</Button></Stack></Center>

  if (portal === 'pos') return <Routes><Route path="*" element={<Pos />} /></Routes>

  if (portal === 'sales') return (
    <Routes>
      <Route path="/" element={<FieldHome />} />
      <Route path="/order" element={<FieldOrder />} />
      <Route path="/mine" element={<FieldMine />} />
      <Route path="/request/:id" element={<FieldRequest />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )

  const home = me.user.role === 'store' ? '/items' : me.user.role === 'sales' ? '/docs/IV' : '/'
  return (
    <Layout>
      <ConfirmHost />
      <Routes>
        <Route path="/" element={me.user.role === 'store' || me.user.role === 'sales' ? <Navigate to={home} replace /> : <Dashboard />} />
        <Route path="/docs/:type" element={<DocList />} />
        <Route path="/new/:type" element={<DocForm />} />
        <Route path="/doc/:id" element={<DocView />} />
        <Route path="/doc/:id/edit" element={<DocForm />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/approvals/:id" element={<ApprovalReview />} />
        <Route path="/customers" element={<Customers />} />
        <Route path="/customers/:id" element={<CustomerView />} />
        <Route path="/suppliers" element={<Suppliers />} />
        <Route path="/items" element={<Items />} />
        <Route path="/items/new" element={<ItemForm />} />
        <Route path="/items/:id" element={<ItemView />} />
        <Route path="/locations" element={<Locations />} />
        <Route path="/accounts" element={<Accounts />} />
        <Route path="/accounts/:id" element={<Ledger />} />
        <Route path="/bank" element={<BankRec />} />
        <Route path="/opening-balances" element={<OpeningBalances />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/settings/template/:id" element={<TemplateEditor />} />
        <Route path="/open" element={<OpenCompany />} />
        <Route path="/audit" element={['admin', 'bookkeeper'].includes(me.user.role) ? <AuditPacks /> : <Navigate to={home} replace />} />
        <Route path="/audit/:id" element={['admin', 'bookkeeper'].includes(me.user.role) ? <AuditPackView /> : <Navigate to={home} replace />} />
        <Route path="/users" element={me.user.role === 'admin' ? <Users /> : <Navigate to={home} replace />} />
        <Route path="/setup" element={me.user.role === 'admin' ? <CompanySetup /> : <Navigate to={home} replace />} />
        <Route path="/reports/:name?" element={<Reports />} />
        <Route path="/login" element={<Navigate to={home} replace />} />
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
    </Layout>
  )
}
