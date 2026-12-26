import { useEffect, useState, type ReactNode } from 'react'
import { AppShell, Box, Burger, Group, NavLink, Select, Text, Menu, Avatar, Badge, ScrollArea, UnstyledButton, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  IconLayoutDashboard, IconFileInvoice, IconShoppingCart, IconTruckDelivery, IconReceipt, IconCash, IconArrowBackUp,
  IconUsers, IconBuildingStore, IconPackage, IconPackageImport, IconAdjustments, IconBook, IconBuildingBank, IconChartBar,
  IconSettings, IconInbox, IconFileText, IconTransfer, IconNotebook, IconLogout, IconTruck, IconCreditCard, IconKey, IconUsersGroup, IconFileCertificate, IconScale, IconShieldLock, IconMapPin,
} from '@tabler/icons-react'
import { useApp } from '../app-context'
import { api } from '../api'
import ThemeToggle from './ThemeToggle'
import ChangePassword from './ChangePassword'
import { TwoStepModal } from './TwoStep'

interface Item { label: string; to: string; icon: any; perm: string; badge?: number }

export default function Layout({ children }: { children: ReactNode }) {
  const [opened, { toggle, close }] = useDisclosure()
  const [pwOpen, { open: openPw, close: closePw }] = useDisclosure()
  const [mfaOpen, { open: openMfa, close: closeMfa }] = useDisclosure()
  const { me, companyId, setCompanyId, can, logout, tick } = useApp()
  const nav = useNavigate(); const loc = useLocation()
  const [pending, setPending] = useState(0)
  const isAdmin = me!.user.role === 'admin' || me!.user.role === 'bookkeeper'

  useEffect(() => {
    if (!can('sales') || companyId === 'ALL') return
    api('/requests?status=submitted', { quiet: true }).then((r: any[]) => setPending(r.length)).catch(() => {})
  }, [companyId, loc.pathname, tick])

  const groups: { title: string; items: Item[] }[] = [
    { title: '', items: [{ label: 'Dashboard', to: '/', icon: IconLayoutDashboard, perm: 'accounting' }] },
    { title: 'Sales', items: [
      { label: 'Order approvals', to: '/approvals', icon: IconInbox, perm: 'sales', badge: pending },
      { label: 'Quotations', to: '/docs/QT', icon: IconFileText, perm: 'sales' },
      { label: 'Sales orders', to: '/docs/SO', icon: IconShoppingCart, perm: 'sales' },
      { label: 'Delivery orders', to: '/docs/DO', icon: IconTruckDelivery, perm: 'delivery' },
      { label: 'Invoices', to: '/docs/IV', icon: IconFileInvoice, perm: 'sales' },
      { label: 'Cash sales (POS)', to: '/docs/CS', icon: IconCash, perm: 'sales' },
      { label: 'Credit notes', to: '/docs/CN', icon: IconArrowBackUp, perm: 'sales' },
      { label: 'Customer receipts', to: '/docs/OR', icon: IconReceipt, perm: 'receipts' },
      { label: 'Customers', to: '/customers', icon: IconUsers, perm: 'sales' },
    ] },
    { title: 'Inventory', items: [
      { label: 'Items & stock', to: '/items', icon: IconPackage, perm: 'stock_view' },
      { label: 'Purchase orders', to: '/docs/PO', icon: IconTruck, perm: 'purchases' },
      { label: 'Goods received', to: '/docs/GR', icon: IconPackageImport, perm: 'purchases' },
      { label: 'Stock adjustments', to: '/docs/AJ', icon: IconAdjustments, perm: 'stock' },
      { label: 'Stock transfers', to: '/docs/ST', icon: IconTransfer, perm: 'stock' },
      { label: 'Stock locations', to: '/locations', icon: IconMapPin, perm: 'stock' },
      { label: 'Suppliers', to: '/suppliers', icon: IconBuildingStore, perm: 'purchases' },
    ] },
    { title: 'Accounting', items: [
      { label: 'Purchase invoices', to: '/docs/PI', icon: IconFileInvoice, perm: 'accounting' },
      { label: 'Supplier payments', to: '/docs/PV', icon: IconCreditCard, perm: 'accounting' },
      { label: 'Journal entries', to: '/docs/JE', icon: IconNotebook, perm: 'accounting' },
      { label: 'Bank transfers', to: '/docs/TR', icon: IconTransfer, perm: 'accounting' },
      { label: 'Chart of accounts', to: '/accounts', icon: IconBook, perm: 'accounting' }, { label: 'Beginning balances', to: '/opening-balances', icon: IconScale, perm: 'accounting' },
      { label: 'Bank reconciliation', to: '/bank', icon: IconBuildingBank, perm: 'accounting' },
    ] },
    { title: 'Reports', items: [{ label: 'Reports', to: '/reports', icon: IconChartBar, perm: can('reports_sales') ? 'reports_sales' : 'reports_stock' },
      ...(['admin', 'bookkeeper'].includes(me!.user.role) ? [{ label: 'Audit pack', to: '/audit', icon: IconFileCertificate, perm: 'accounting' }] : [])] },
    { title: '', items: [{ label: 'Settings & backup', to: '/settings', icon: IconSettings, perm: 'accounting' },
      ...(me!.user.role === 'admin' ? [{ label: 'Users & logins', to: '/users', icon: IconUsersGroup, perm: 'accounting' }] : [])] },
  ]

  const active = (to: string) => to === '/' ? loc.pathname === '/' : loc.pathname.startsWith(to) || (to.startsWith('/docs/') && loc.pathname.startsWith('/new/' + to.slice(6)))
  const companies = [...me!.companies.map(c => ({ value: String(c.id), label: c.name })),
    ...(isAdmin && me!.companies.length > 1 ? [{ value: 'ALL', label: me!.companies.length === 2 ? 'Both companies (combined)' : 'All companies (combined)' }] : []),
    ...(me!.user.role === 'admin' ? [{ value: 'NEW', label: '+ Set up a new company…' }] : [])]

  return (
    <AppShell header={{ height: 56 }} navbar={{ width: 248, breakpoint: 'sm', collapsed: { mobile: !opened } }} padding="lg">
      <AppShell.Header px="md">
        <Group h="100%" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <UnstyledButton onClick={() => nav('/')}><Title order={4} c="var(--mantine-color-blue-text)" style={{ whiteSpace: 'nowrap' }}>MSB Ledger</Title></UnstyledButton>
          </Group>
          <Group gap="sm" wrap="nowrap">
            <Select size="sm" w={250} maw="42vw" searchable selectFirstOptionOnChange nothingFoundMessage="No match" data={companies} value={companyId} allowDeselect={false}
              onChange={v => { if (v === 'NEW') return nav('/setup'); setCompanyId(v!); if (v === 'ALL' && !loc.pathname.startsWith('/reports') && loc.pathname !== '/') nav('/') }} aria-label="Company" />
            <ThemeToggle />
            <Menu position="bottom-end">
              <Menu.Target>
                <UnstyledButton><Group gap={8} wrap="nowrap"><Avatar size="sm" color="blue">{me!.user.full_name[0]}</Avatar>
                  <Box style={{ lineHeight: 1.1 }} className="no-print" visibleFrom="sm"><Text size="sm" fw={600}>{me!.user.full_name}</Text><Text size="xs" c="dimmed">{me!.user.role.replace('_', ' ')}</Text></Box></Group></UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown><Menu.Item leftSection={<IconKey size={16} />} onClick={openPw}>Change my password</Menu.Item>
                <Menu.Item leftSection={<IconShieldLock size={16} />} onClick={openMfa}>Two-step sign-in</Menu.Item>
                <Menu.Item leftSection={<IconLogout size={16} />} onClick={logout}>Sign out</Menu.Item></Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        <ScrollArea>
          {groups.map((g, i) => {
            const items = g.items.filter(it => can(it.perm))
            if (!items.length) return null
            return (
              <div key={i}>
                {g.title && <Text size="xs" fw={700} c="dimmed" tt="uppercase" px="sm" mt="md" mb={4}>{g.title}</Text>}
                {items.map(it => (
                  <NavLink key={it.to} label={it.label} leftSection={<it.icon size={18} stroke={1.6} />} active={active(it.to)}
                    rightSection={it.badge ? <Badge size="sm" color="orange" circle>{it.badge}</Badge> : null}
                    onClick={() => { nav(it.to); close() }} style={{ borderRadius: 8 }} />
                ))}
              </div>
            )
          })}
        </ScrollArea>
      </AppShell.Navbar>
      <AppShell.Main>{children}</AppShell.Main>
      <ChangePassword opened={pwOpen} onClose={closePw} />
      <TwoStepModal opened={mfaOpen} onClose={closeMfa} />
    </AppShell>
  )
}
