import { Routes, Route, Navigate } from 'react-router-dom'
import { Box, Button, Center, Loader, Stack, Text } from '@mantine/core'
import { useApp } from './app-context'
import { session, PORTAL } from './api'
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

const ALLOWED: Record<string, string[]> = {
  admin: ['admin', 'bookkeeper', 'sales', 'store'],
  sales: ['field_sales', 'admin'],
  pos: ['cashier', 'sales', 'admin'],
}

export default function App() {
  const { me, logout } = useApp()
  const portal = PORTAL ?? 'admin'
  if (!session.token()) return <Routes><Route path="*" element={<Login />} /></Routes>
  if (!me) return <Center h="100vh"><Loader /></Center>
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
        <Route path="/accounts" element={<Accounts />} />
        <Route path="/accounts/:id" element={<Ledger />} />
        <Route path="/bank" element={<BankRec />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/setup" element={me.user.role === 'admin' ? <CompanySetup /> : <Navigate to={home} replace />} />
        <Route path="/reports/:name?" element={<Reports />} />
        <Route path="/login" element={<Navigate to={home} replace />} />
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
    </Layout>
  )
}
