import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Badge, Group, Paper, Stack, Text, ThemeIcon, Title, UnstyledButton } from '@mantine/core'
import { IconBuilding, IconBuildingCommunity, IconChevronRight } from '@tabler/icons-react'
import { useApp, fmtDate } from '../app-context'

/** "Open an existing company" after signing in: like Peachtree's Open Company dialog. One company opens straight away. */
export default function OpenCompany() {
  const { me, setCompanyId } = useApp(); const nav = useNavigate()
  const comps = me!.companies
  const open = (id: string) => { setCompanyId(id); nav('/', { replace: true }) }
  useEffect(() => { if (comps.length === 1) open(String(comps[0].id)) }, [])
  const combined = comps.length > 1 && ['admin', 'bookkeeper'].includes(me!.user.role)
  const Row = ({ id, icon: Icon, name, sub, badge }: { id: string; icon: any; name: string; sub: string; badge?: string }) => (
    <UnstyledButton onClick={() => open(id)} className="clickable" style={{ borderRadius: 10, padding: '12px 14px', display: 'block', width: '100%' }}>
      <Group wrap="nowrap"><ThemeIcon size={40} radius="md" variant="light"><Icon size={22} /></ThemeIcon>
        <div style={{ flex: 1 }}><Group gap="xs"><Text fw={650}>{name}</Text>{badge && <Badge size="xs" variant="light">{badge}</Badge>}</Group><Text size="sm" c="dimmed">{sub}</Text></div>
        <IconChevronRight size={18} opacity={0.5} /></Group>
    </UnstyledButton>
  )
  return (
    <Stack maw={640} mx="auto" mt="lg">
      <div><Title order={2}>Open a company</Title><Text c="dimmed">Signed in as {me!.user.full_name}. Choose the company to work in; you can switch any time from the picker at the top.</Text></div>
      <Paper withBorder radius="md" p="xs">
        {comps.map(c => <Row key={c.id} id={String(c.id)} icon={IconBuilding} name={c.name} badge={c.code}
          sub={[c.source_system, c.first_period && `data from ${fmtDate(c.first_period)}`, c.locked_until && `locked to ${fmtDate(c.locked_until)}`].filter(Boolean).join(' · ')} />)}
        {combined && <Row id="ALL" icon={IconBuildingCommunity} name="All companies (combined)" sub="Reports and dashboard across all your companies, with sales between them removed." />}
      </Paper>
    </Stack>
  )
}
