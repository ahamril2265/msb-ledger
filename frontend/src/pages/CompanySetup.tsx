import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert, Badge, Button, Checkbox, Grid, Group, List, Modal, NumberInput, Paper, PasswordInput, Radio, ScrollArea, Select, SimpleGrid, Stack, Stepper,
  Table, Text, TextInput, ThemeIcon, Title, UnstyledButton,
} from '@mantine/core'
import {
  IconBuildingSkyscraper, IconBuildingStore, IconCheck, IconDoorEnter, IconFileSpreadsheet, IconCalendar, IconListDetails,
  IconScale, IconSend, IconTruck, IconTool, IconBuildingFactory2, IconBackhoe, IconBriefcase, IconUserShield,
} from '@tabler/icons-react'
import { api, ok, MIN_PASSWORD, PASSWORD_HINT } from '../api'
import ThemeToggle from '../components/ThemeToggle'
import { CodeInput } from '../components/TwoStep'
import LoginSheet, { type NewLogin } from '../components/LoginSheet'
import { useApp } from '../app-context'

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const INDUSTRY_ICON: Record<string, any> = { retail: IconBuildingStore, distribution: IconTruck, service: IconBriefcase, manufacturing: IconBuildingFactory2, construction: IconBackhoe }
const TYPE_LABEL: Record<string, string> = { asset: 'Asset', liability: 'Liability', equity: 'Equity', income: 'Income', cogs: 'Cost of sales', expense: 'Expense' }

interface Options {
  templates: { key: string; name: string; about: string; accounts: { code: string; name: string; type: string; essential: boolean }[] }[]
  methods: Record<string, string>; business_types: string[]; companies: { id: number; name: string }[]
  essential: { code: string; name: string; type: string }[]
}

const thisYear = new Date().getFullYear()
const blank = {
  name: '', code: '', business_type: 'Sdn Bhd (private limited)', reg_no: '', tax_no: '', address1: '', address2: '', city: '', district: '', postcode: '',
  country: 'Brunei Darussalam', phone: '', fax: '', email: '', website: '',
  chart_method: 'industry', industry: 'retail', copy_from: null as number | null,
  accounting_method: 'accrual', posting_method: 'real_time',
  fiscal_year_start: 1, fy_year: thisYear, first_month: new Date().getMonth() + 1, first_year: thisYear, lock_before_first_period: true,
  currency_symbol: 'B$', cust_terms_days: 30, cust_credit_limit: 5000, supp_terms_days: 30,
  owner_full_name: '', owner_username: 'owner', owner_password: '', owner_password2: '', owner_code: '', staff_logins: false,
}
type Form = typeof blank

/** One explained choice, styled like Peachtree's radio pages. */
function Choice({ value, label, children, disabled }: { value: string; label: string; children?: any; disabled?: boolean }) {
  return <Radio value={value} disabled={disabled} label={<Text fw={600} c={disabled ? 'dimmed' : undefined}>{label}</Text>}
    description={children} styles={{ body: { alignItems: 'flex-start' }, description: { marginTop: 4, fontSize: 14 } }} />
}

function Page({ icon: Icon, title, intro, children }: { icon: any; title: string; intro?: string; children: any }) {
  return (
    <Paper withBorder radius="md" p="xl" mih={420}>
      <Group align="flex-start" wrap="nowrap" gap="xl">
        <ThemeIcon size={72} radius="md" variant="light" visibleFrom="sm"><Icon size={40} /></ThemeIcon>
        <Stack gap="md" style={{ flex: 1, minWidth: 0 }}>
          <div><Title order={3}>{title}</Title>{intro && <Text c="dimmed" mt={4}>{intro}</Text>}</div>
          {children}
        </Stack>
      </Group>
    </Paper>
  )
}

/** firstRun: a brand-new system with no logins yet. The wizard runs before sign-in and creates the owner's login at the end.
 *  ownerSignIn: started from the start screen while signed out; the last step asks an existing owner to sign in to create it. */
export default function CompanySetup({ firstRun = false, ownerSignIn = false, onSignedIn, onBack }: { firstRun?: boolean; ownerSignIn?: boolean; onSignedIn?: () => void; onBack?: () => void }) {
  const nav = useNavigate(); const { me, reload, setCompanyId } = useApp()
  const [opt, setOpt] = useState<Options | null>(null)
  const [f, setF] = useState<Form>(ownerSignIn ? { ...blank, owner_username: '' } : blank); const [step, setStep] = useState(0); const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(''); const [preview, setPreview] = useState<string | null>(null)
  const [done, setDone] = useState<{ id: number; code: string; accounts: number; staff?: NewLogin[] } | null>(null)
  const set = (patch: Partial<Form>) => { setF(x => ({ ...x, ...patch })); setErr('') }
  useEffect(() => { api<Options>('/setup/options').then(o => { setOpt(o); if (o.companies[0]) set({ copy_from: o.companies[0].id }) }) }, [])
  const [first] = useState(firstRun || (!ownerSignIn && !me?.companies.length))
  const tpl = opt?.templates.find(t => t.key === f.industry)
  const firstPeriod = `${f.first_year}-${String(f.first_month).padStart(2, '0')}-01`
  const fyEnd = MONTHS[(f.fiscal_year_start + 10) % 12]

  const checks: (() => string)[] = [
    () => '',
    () => !f.name.trim() ? 'Enter the company name.' : f.email && !f.email.includes('@') ? 'That email address does not look right.' : '',
    () => f.chart_method === 'copy' && !f.copy_from ? 'Choose the company to copy from.' : '',
    () => '', () => '',
    () => '',
    () => !f.currency_symbol.trim() ? 'Enter a currency symbol, for example B$.' : '',
    ...(firstRun ? [() => !/^[a-z0-9._-]{3,30}$/.test(f.owner_username.trim().toLowerCase()) ? 'Username: 3 to 30 letters, digits, dots, dashes or underscores, no spaces.'
      : f.owner_password.length < MIN_PASSWORD ? 'Password: at least 12 characters.' : f.owner_password !== f.owner_password2 ? 'The two passwords are different.' : ''] : []),
    ...(ownerSignIn ? [() => !f.owner_username.trim() || !f.owner_password ? "Enter the owner's username and password." : ''] : []),
  ]
  const next = () => { const e = checks[step]?.() || ''; if (e) return setErr(e); setErr(''); setStep(s => s + 1) }
  const create = async () => {
    setBusy(true)
    try {
      const { fy_year, first_month, first_year, owner_password2, owner_full_name, owner_username, owner_password, owner_code, staff_logins, ...company } = f
      const body = { ...company, first_period: firstPeriod, copy_from: f.chart_method === 'copy' ? f.copy_from : null }
      if (firstRun) {
        const r = await api<{ id: number; code: string; accounts: number; staff: NewLogin[] }>('/setup/first',
          { body: { ...body, owner_full_name, owner_username: owner_username.trim().toLowerCase(), owner_password, staff_logins } })
        await reload()                                     // signed in as the new owner
        setDone(r)
      } else if (ownerSignIn) {
        const r = await api<{ id: number; code: string; accounts: number }>('/start/create',
          { body: { ...body, owner_username: owner_username.trim().toLowerCase(), owner_password, owner_code }, quiet: true }).catch(e => { setErr(e.message); throw e })
        setDone(r)
      } else {
        setDone(await api<{ id: number; code: string; accounts: number }>('/companies', { body }))
      }
      ok(`${f.name} is set up`)
    } catch { /* shown already: the error box (owner sign-in) or a notification */ } finally { setBusy(false) }
  }
  const open = async () => {
    setCompanyId(String(done!.id))
    if (ownerSignIn) { window.location.href = '/admin/'; return }
    await reload(); onSignedIn?.(); nav('/')
  }

  const accounts = useMemo(() => f.chart_method === 'industry' ? tpl?.accounts : f.chart_method === 'build' ? opt?.essential.map(a => ({ ...a, essential: true })) : null, [f.chart_method, tpl, opt])

  if (!opt) return null
  if (done) return (
    <Paper withBorder radius="md" p="xl" maw={760} mx="auto" mt="lg">
      <Group mb="md"><ThemeIcon color="teal" size={48} radius="xl"><IconCheck size={28} /></ThemeIcon><div><Title order={3}>{f.name} is ready</Title>
        <Text c="dimmed">Company code {done.code} · {done.accounts} accounts in the chart</Text></div></Group>
      {firstRun && <Alert color="teal" variant="light" mb="md">You're signed in as <b>{f.owner_username.trim().toLowerCase()}</b>. Use this username and your password on the Office sign-in page from now on.</Alert>}
      {!!done.staff?.length && <Paper withBorder p="md" radius="md" mb="md"><Text fw={600} mb="xs">Staff logins</Text><LoginSheet logins={done.staff} /></Paper>}
      <Text fw={600} mb="xs">What to do next</Text>
      <List spacing="xs" mb="lg">
        <List.Item>Enter <b>opening balances</b> (bank, cash, stock, what customers owe and what you owe), dated {MONTHS[f.first_month - 1]} {f.first_year}: Journal entries → New.</List.Item>
        <List.Item>Add your <b>customers</b>, <b>suppliers</b> and <b>items</b>. New customers get {f.cust_terms_days} days terms and a {f.currency_symbol} {Number(f.cust_credit_limit).toLocaleString()} credit limit by default.</List.Item>
        <List.Item>Add <b>bank accounts</b> or other accounts you need under Chart of accounts.</List.Item>
        {f.lock_before_first_period && <List.Item>Nothing dated before {MONTHS[f.first_month - 1]} {f.first_year} can be posted. Change this under Settings → Period lock.</List.Item>}
      </List>
      <Group justify="flex-end">{!first && <Button variant="default" onClick={() => nav('/settings')}>Back to settings</Button>}<Button onClick={open}>Open {f.name}</Button></Group>
    </Paper>
  )

  const steps = [
    { label: 'Welcome', page: (
      <Page icon={IconDoorEnter} title="Welcome to New Company Setup" intro={first ? 'There are no companies in MSB Ledger yet. This wizard sets up your first one.' : 'This wizard walks you through creating a new company.'}>
        <Text>You will be asked about:</Text>
        <List spacing="xs" icon={<ThemeIcon size={20} radius="xl" variant="light"><IconCheck size={13} /></ThemeIcon>}>
          <List.Item>Your company's name, registration and address</List.Item>
          <List.Item>Your chart of accounts</List.Item>
          <List.Item>Your accounting method</List.Item>
          <List.Item>Your posting method</List.Item>
          <List.Item>Your accounting periods (financial year)</List.Item>
          <List.Item>Defaults for customers, suppliers, stock and currency</List.Item>
          {firstRun && <List.Item>Your owner login (username and password)</List.Item>}
          {ownerSignIn && <List.Item>At the end, the owner signs in to create it</List.Item>}
        </List>
        <Text size="sm" c="dimmed">You can change the company details and defaults later under Settings. Nothing is created until you click Finish.</Text>
      </Page>) },
    { label: 'Company', page: (
      <Page icon={IconBuildingSkyscraper} title="Company information" intro="These details print on invoices, receipts and statements.">
        <Grid>
          <Grid.Col span={{ base: 12, md: 8 }}><TextInput label="Company name" required value={f.name} onChange={e => set({ name: e.currentTarget.value })} data-autofocus /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 4 }}><Select label="Business type" data={opt.business_types} value={f.business_type} onChange={v => set({ business_type: v! })} allowDeselect={false} /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}><TextInput label="Registration no." placeholder="e.g. RC/00012345" value={f.reg_no} onChange={e => set({ reg_no: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}><TextInput label="Tax reference no." placeholder="optional" value={f.tax_no} onChange={e => set({ tax_no: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}><TextInput label="Address line 1" value={f.address1} onChange={e => set({ address1: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}><TextInput label="Address line 2" value={f.address2} onChange={e => set({ address2: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, sm: 4 }}><TextInput label="City / town" value={f.city} onChange={e => set({ city: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 6, sm: 4 }}><Select label="District" data={['Brunei-Muara', 'Tutong', 'Belait', 'Temburong']} clearable value={f.district || null} onChange={v => set({ district: v || '' })} /></Grid.Col>
          <Grid.Col span={{ base: 6, sm: 4 }}><TextInput label="Postcode" placeholder="e.g. BE1518" value={f.postcode} onChange={e => set({ postcode: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, sm: 6 }}><TextInput label="Country" value={f.country} onChange={e => set({ country: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 6, sm: 3 }}><TextInput label="Telephone" placeholder="+673" value={f.phone} onChange={e => set({ phone: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 6, sm: 3 }}><TextInput label="Fax" value={f.fax} onChange={e => set({ fax: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, sm: 6 }}><TextInput label="Email" type="email" value={f.email} onChange={e => set({ email: e.currentTarget.value })} /></Grid.Col>
          <Grid.Col span={{ base: 12, sm: 6 }}><TextInput label="Website" value={f.website} onChange={e => set({ website: e.currentTarget.value })} /></Grid.Col>
        </Grid>
      </Page>) },
    { label: 'Chart of accounts', page: (
      <Page icon={IconFileSpreadsheet} title="Chart of accounts" intro="The list of ledger accounts your transactions are sorted into. Choose how to start; you can add or rename accounts later.">
        <Radio.Group value={f.chart_method} onChange={v => set({ chart_method: v })}>
          <Stack gap="sm">
            <Choice value="industry" label={opt.methods.industry}>A ready-made chart for retail, distribution, service, manufacturing or construction.</Choice>
            <Choice value="copy" label={opt.methods.copy} disabled={!opt.companies.length}>Same accounts as a company already in MSB Ledger (without its customers, suppliers or balances).</Choice>
            <Choice value="build" label={opt.methods.build}>Only the {opt.essential.length} accounts MSB Ledger needs to post sales, purchases, stock and payments. Add the rest yourself.</Choice>
          </Stack>
        </Radio.Group>
        {f.chart_method === 'industry' && <>
          <Text fw={600} mt="xs">Which of these is closest to your business?</Text>
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
            {opt.templates.map(t => { const I = INDUSTRY_ICON[t.key] || IconBuildingStore; const on = f.industry === t.key; return (
              <UnstyledButton key={t.key} onClick={() => set({ industry: t.key })} aria-pressed={on}>
                <Paper withBorder p="sm" radius="md" style={{ borderColor: on ? 'var(--mantine-color-blue-6)' : undefined, borderWidth: on ? 2 : 1, background: on ? 'var(--mantine-color-blue-light)' : undefined, height: '100%' }}>
                  <Group gap="xs" mb={4} wrap="nowrap"><I size={20} /><Text fw={600}>{t.name}</Text></Group><Text size="sm" c="dimmed">{t.about}</Text>
                </Paper>
              </UnstyledButton>) })}
          </SimpleGrid>
        </>}
        {f.chart_method === 'copy' && <Select label="Copy from" data={opt.companies.map(c => ({ value: String(c.id), label: c.name }))} value={f.copy_from ? String(f.copy_from) : null} onChange={v => set({ copy_from: v ? Number(v) : null })} w={320} allowDeselect={false} />}
        {accounts && <Group><Button variant="light" leftSection={<IconListDetails size={16} />} onClick={() => setPreview(f.chart_method)}>View chart of accounts ({accounts.length})</Button></Group>}
      </Page>) },
    { label: 'Accounting method', page: (
      <Page icon={IconScale} title="Accounting method" intro="When income and expenses count in your books.">
        <Radio.Group value={f.accounting_method} onChange={v => set({ accounting_method: v })}>
          <Stack gap="md">
            <Choice value="accrual" label="Accrual">Income is recorded when you invoice customers, and expenses when you receive bills from suppliers, whenever the cash actually moves. Most companies use this method, and it is how SQL Account keeps its books.</Choice>
            <Choice value="cash" label="Cash (not available)" disabled>Income recorded only when cash is received and expenses only when paid. MSB Ledger keeps accrual books, so unpaid invoices and bills always show in what customers owe you and what you owe suppliers.</Choice>
          </Stack>
        </Radio.Group>
        <Alert color="gray" variant="light">The accounting method cannot be changed once the company is set up.</Alert>
      </Page>) },
    { label: 'Posting method', page: (
      <Page icon={IconSend} title="Posting method" intro="How documents reach the ledger after you enter them.">
        <Radio.Group value={f.posting_method} onChange={v => set({ posting_method: v })}>
          <Stack gap="md">
            <Choice value="real_time" label="Real time">Invoices, receipts and other documents post to the ledger as soon as they are saved. Reports are always up to date. Most companies use this method.</Choice>
            <Choice value="batch" label="Batch (review before posting)">New documents are saved as drafts first. Someone checks them and posts them in a group, so mistakes are caught before they reach the books.</Choice>
          </Stack>
        </Radio.Group>
        <Alert color="gray" variant="light">You can change the posting method at any time under Settings. Till sales from the POS always post straight away.</Alert>
      </Page>) },
    { label: 'Accounting periods', page: (
      <Page icon={IconCalendar} title="Accounting periods" intro="MSB Ledger uses 12 monthly periods. Tell it when your financial year starts and when you start entering data.">
        <Group align="flex-end" gap="sm"><Select label="First financial year starts in" data={MONTHS.map((m, i) => ({ value: String(i + 1), label: m }))} value={String(f.fiscal_year_start)}
          onChange={v => set({ fiscal_year_start: Number(v) })} w={200} allowDeselect={false} />
          <Select data={[thisYear - 1, thisYear, thisYear + 1].map(String)} value={String(f.fy_year)} onChange={v => set({ fy_year: Number(v) })} w={110} allowDeselect={false} aria-label="Year" /></Group>
        <Text size="sm" c="dimmed">Your financial year runs {MONTHS[f.fiscal_year_start - 1]} to {fyEnd}. Reports start from the beginning of the financial year.</Text>
        <Group align="flex-end" gap="sm"><Select label="First month you will be entering data" data={MONTHS.map((m, i) => ({ value: String(i + 1), label: m }))} value={String(f.first_month)}
          onChange={v => set({ first_month: Number(v) })} w={200} allowDeselect={false} />
          <Select data={[thisYear - 1, thisYear, thisYear + 1].map(String)} value={String(f.first_year)} onChange={v => set({ first_year: Number(v) })} w={110} allowDeselect={false} aria-label="Year" /></Group>
        <Checkbox checked={f.lock_before_first_period} onChange={e => set({ lock_before_first_period: e.currentTarget.checked })}
          label={`Block anything dated before ${MONTHS[f.first_month - 1]} ${f.first_year}`} description="Stops documents landing in a period before your opening balances. You can unlock it under Settings." />
      </Page>) },
    { label: 'Defaults', page: (
      <Page icon={IconTool} title="Defaults" intro="Starting values for new customers, suppliers and stock. You can change them per customer or supplier, and here later under Settings.">
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <Paper withBorder p="md" radius="md"><Text fw={600} mb="xs">Customers</Text>
            <NumberInput label="Payment terms (days)" min={0} value={f.cust_terms_days} onChange={v => set({ cust_terms_days: Number(v) || 0 })} mb="xs" />
            <NumberInput label="Credit limit" min={0} thousandSeparator="," prefix={f.currency_symbol + ' '} value={f.cust_credit_limit} onChange={v => set({ cust_credit_limit: Number(v) || 0 })} mb="xs" />
            <Text size="sm" c="dimmed">Invoices age by due date. Sales over the limit get a warning.</Text></Paper>
          <Paper withBorder p="md" radius="md"><Text fw={600} mb="xs">Suppliers</Text>
            <NumberInput label="Payment terms (days)" min={0} value={f.supp_terms_days} onChange={v => set({ supp_terms_days: Number(v) || 0 })} mb="xs" />
            <Text size="sm" c="dimmed">Bills age by due date.</Text></Paper>
          <Paper withBorder p="md" radius="md"><Text fw={600} mb="xs">Stock costing</Text>
            <Text size="sm"><b>Weighted average</b>, worked out on every sale, so profit is always live.</Text>
            <Text size="sm" c="dimmed" mt={4}>Used for every company in MSB Ledger.</Text></Paper>
          <Paper withBorder p="md" radius="md"><Text fw={600} mb="xs">Currency</Text>
            <TextInput label="Symbol in front of amounts" value={f.currency_symbol} onChange={e => set({ currency_symbol: e.currentTarget.value })} w={140} />
            <Text size="sm" c="dimmed" mt={4}>For example B$, BND or RM.</Text></Paper>
        </SimpleGrid>
      </Page>) },
    ...(firstRun ? [{ label: 'Your login', page: (
      <Page icon={IconUserShield} title="Your owner login" intro="You'll use this to sign in from now on, ideally together with a code from an authenticator app on your phone (offered right after this). The owner can see and change everything, approve orders and set up more companies.">
        <Stack maw={420}>
          <TextInput label="Your name" placeholder="Business Owner" value={f.owner_full_name} onChange={e => set({ owner_full_name: e.currentTarget.value })} />
          <TextInput label="Username" required value={f.owner_username} onChange={e => set({ owner_username: e.currentTarget.value })} autoComplete="username" description="No spaces. Not case sensitive." />
          <PasswordInput label="Password" required value={f.owner_password} onChange={e => set({ owner_password: e.currentTarget.value })} autoComplete="new-password" description={PASSWORD_HINT} />
          <PasswordInput label="Confirm password" required value={f.owner_password2} onChange={e => set({ owner_password2: e.currentTarget.value })} autoComplete="new-password" />
          <Checkbox checked={f.staff_logins} onChange={e => set({ staff_logins: e.currentTarget.checked })} label="Also create a login for each staff role"
            description="books, counter, store (office), ali and siti (field sales), till1 (POS till). Each gets its own temporary password, shown once when setup finishes; it works for 24 hours and they choose their own at the first sign-in." />
        </Stack>
      </Page>) }] : []),
    ...(ownerSignIn ? [{ label: 'Owner sign-in', page: (
      <Page icon={IconUserShield} title="Owner sign-in" intro="Only the owner can create a company. Sign in to create it; you'll stay signed in afterwards.">
        <Stack maw={420}>
          <TextInput label="Owner username" required value={f.owner_username} onChange={e => set({ owner_username: e.currentTarget.value })} autoComplete="username" />
          <PasswordInput label="Password" required value={f.owner_password} onChange={e => set({ owner_password: e.currentTarget.value })} autoComplete="current-password" />
          <CodeInput value={f.owner_code} onChange={v => set({ owner_code: v })} />
          <Text size="xs" c="dimmed">Leave the code empty if two-step sign-in is turned off for this login. The code changes every 30 seconds. If it has changed by the time you click Finish, come back to this step and type the new one.</Text>
        </Stack>
      </Page>) }] : []),
    { label: 'Finish', page: (
      <Page icon={IconCheck} title="Ready to create the company" intro="Check the details below, then click Finish.">
        <Table withRowBorders={false} verticalSpacing={4} maw={620}><Table.Tbody>
          {[
            ['Company', `${f.name} (${f.business_type})`],
            ['Registration', [f.reg_no, f.tax_no && `tax ${f.tax_no}`].filter(Boolean).join(' · ') || '—'],
            ['Address', [f.address1, f.address2, f.city, f.district, f.postcode, f.country].filter(Boolean).join(', ')],
            ['Contact', [f.phone, f.email, f.website].filter(Boolean).join(' · ') || '—'],
            ['Chart of accounts', f.chart_method === 'industry' ? `${tpl?.name} (${tpl?.accounts.length} accounts)` : f.chart_method === 'copy' ? `Copied from ${opt.companies.find(c => c.id === f.copy_from)?.name}` : `Essential accounts only (${opt.essential.length})`],
            ['Accounting method', 'Accrual'],
            ['Posting method', f.posting_method === 'batch' ? 'Batch: drafts first, posted after review' : 'Real time'],
            ['Financial year', `${MONTHS[f.fiscal_year_start - 1]} to ${fyEnd}`],
            ['Entering data from', `${MONTHS[f.first_month - 1]} ${f.first_year}${f.lock_before_first_period ? ', earlier dates blocked' : ''}`],
            ['Customer defaults', `${f.cust_terms_days} days, credit limit ${f.currency_symbol} ${Number(f.cust_credit_limit).toLocaleString()}`],
            ['Supplier defaults', `${f.supp_terms_days} days`],
            ['Stock costing', 'Weighted average'],
            ...(ownerSignIn ? [['Created by', f.owner_username.trim().toLowerCase()]] : []),
            ...(firstRun ? [['Owner login', `${f.owner_username.trim().toLowerCase()}${f.staff_logins ? ' + a login for each staff role' : ''}`]] : []),
          ].map(([k, v]) => <Table.Tr key={k}><Table.Td w={180}><Text size="sm" c="dimmed">{k}</Text></Table.Td><Table.Td><Text size="sm">{v}</Text></Table.Td></Table.Tr>)}
        </Table.Tbody></Table>
      </Page>) },
  ]

  return (
    <Stack maw={1000} mx="auto">
      {onBack && <Button variant="subtle" onClick={onBack} style={{ alignSelf: 'flex-start' }}>← Back to start</Button>}
      <Group justify="space-between"><Title order={2}>New Company Setup</Title><Group gap="xs">{(firstRun || ownerSignIn) && <ThemeToggle />}{!first && !firstRun && !ownerSignIn && <Button variant="subtle" onClick={() => nav(-1)}>Cancel</Button>}</Group></Group>
      <Stepper active={step} onStepClick={i => i < step && setStep(i)} size="xs" allowNextStepsSelect={false} wrap>
        {steps.map(s => <Stepper.Step key={s.label} label={s.label} />)}
      </Stepper>
      {steps[step].page}
      {err && <Alert color="red">{err}</Alert>}
      <Group justify="space-between">
        <Text size="sm" c="dimmed">Step {step + 1} of {steps.length}</Text>
        <Group>
          <Button variant="default" disabled={step === 0} onClick={() => { setErr(''); setStep(s => s - 1) }}>Back</Button>
          {step < steps.length - 1 ? <Button onClick={next}>Next</Button> : <Button color="teal" loading={busy} onClick={create}>Finish</Button>}
        </Group>
      </Group>

      <Modal opened={!!preview} onClose={() => setPreview(null)} size="lg" title={f.chart_method === 'industry' ? `Chart of accounts: ${tpl?.name}` : 'Essential accounts'}>
        <ScrollArea.Autosize mah="65vh">
          <Table striped verticalSpacing={4}><Table.Thead><Table.Tr><Table.Th>Code</Table.Th><Table.Th>Account</Table.Th><Table.Th>Type</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{accounts?.map(a => <Table.Tr key={a.code}><Table.Td>{a.code}</Table.Td>
              <Table.Td>{a.name} {a.essential && <Badge size="xs" variant="light" ml={4}>needed for posting</Badge>}</Table.Td><Table.Td>{TYPE_LABEL[a.type]}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
        </ScrollArea.Autosize>
      </Modal>
    </Stack>
  )
}
