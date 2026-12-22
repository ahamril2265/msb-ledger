import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Badge, Button, Grid, Group, Paper, Table, Text, Title } from '@mantine/core'
import { IconInbox, IconAlertTriangle } from '@tabler/icons-react'
import { api } from '../api'
import { useApp, DOC_NAMES, fmtDate, qty } from '../app-context'
import BarChart from '../components/BarChart'

export default function Dashboard() {
  const nav = useNavigate(); const { money, companyId, company, me, tick } = useApp(); const [d, setD] = useState<any>(null)
  useEffect(() => { api(`/reports/dashboard${companyId === 'ALL' ? '?company=ALL' : ''}`).then(setD) }, [companyId, tick])
  if (!d) return null
  const all = companyId === 'ALL'
  const month = new Date(d.month).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
  const kpis: [string, string, string?][] = [
    ['Sales this month', money(d.sales_month), `${d.invoices_month} invoices & cash sales`],
    ...(d.gross_profit != null ? [['Gross profit this month', money(d.gross_profit), Number(d.sales_month) ? `${Math.round(Number(d.gross_profit) / Number(d.sales_month) * 100)}% margin` : '']] as any : []),
    ['Customers owe us', money(d.receivable), 'including balances brought forward'],
    ['Cash & bank', money(d.cash_bank)],
    ['We owe suppliers', money(d.payable)],
    ...(d.stock_value != null ? [['Stock value', money(d.stock_value), 'weighted average cost']] as any : []),
  ]
  return (
    <>
      <Group justify="space-between" mb="md">
        <div><Title order={2}>{all ? 'Both companies' : company?.name}</Title><Text c="dimmed">{month}{all && d.eliminated_intercompany ? ' · sales between Rockwin and Mustawa are excluded' : ''}</Text></div>
        {!all && <Group><Button variant="light" onClick={() => nav('/new/IV')}>New invoice</Button><Button onClick={() => nav('/new/CS')}>New cash sale</Button></Group>}
      </Group>
      {!all && d.pending_requests.n > 0 && (
        <Alert color="orange" variant="light" mb="md" icon={<IconInbox size={20} />} title={`${d.pending_requests.n} order${d.pending_requests.n > 1 ? 's' : ''} from field sales waiting for approval`}>
          <Group justify="space-between"><Text size="sm">Worth {money(d.pending_requests.s)} in total.</Text><Button size="xs" color="orange" onClick={() => nav('/approvals')}>Review now</Button></Group>
        </Alert>)}
      <Grid mb="md">
        {kpis.map(([k, v, sub]) => <Grid.Col key={k} span={{ base: 6, md: 4, lg: 2 }}><Paper withBorder radius="md" p="md" h="100%">
          <Text size="sm" c="dimmed">{k}</Text><Text className="kpi-value">{v}</Text>{sub && <Text size="xs" c="dimmed">{sub}</Text>}</Paper></Grid.Col>)}
      </Grid>
      <Grid>
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <Paper withBorder radius="md" p="md" mb="md">
            <Group justify="space-between" mb="xs"><Text fw={600}>Monthly sales</Text><Button size="xs" variant="subtle" onClick={() => nav('/reports/profit-loss')}>Profit & loss</Button></Group>
            <BarChart rows={d.series} money={money} />
          </Paper>
          <Paper withBorder radius="md" p="md">
            <Text fw={600} mb="xs">Latest activity</Text>
            <Table verticalSpacing={4} fz="sm" highlightOnHover><Table.Tbody>
              {d.recent.map((r: any) => <Table.Tr key={r.id} className={all ? '' : 'clickable'} onClick={() => !all && nav('/doc/' + r.id)}>
                <Table.Td>{fmtDate(r.doc_date)}</Table.Td><Table.Td>{DOC_NAMES[r.doc_type]} {r.doc_no}</Table.Td><Table.Td c="dimmed">{r.party}</Table.Td>
                {all && <Table.Td><Badge variant="light" size="sm">{r.company}</Badge></Table.Td>}<Table.Td className="num">{money(r.total)}</Table.Td></Table.Tr>)}
            </Table.Tbody></Table>
          </Paper>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Paper withBorder radius="md" p="md" mb="md">
            <Group justify="space-between" mb="xs"><Text fw={600}>Stock to reorder</Text>{d.low_stock_count > 0 && <Badge color="orange" leftSection={<IconAlertTriangle size={12} />}>{d.low_stock_count}</Badge>}</Group>
            {d.low_stock.length ? <Table verticalSpacing={4} fz="sm"><Table.Tbody>{d.low_stock.map((r: any) => <Table.Tr key={r.id + r.company} className={all ? '' : 'clickable'} onClick={() => !all && nav('/items/' + r.id)}>
              <Table.Td><Text size="sm" fw={600}>{r.code}</Text><Text size="xs" c="dimmed" lineClamp={1}>{r.description}</Text></Table.Td>
              <Table.Td className="num"><Text size="sm" c={Number(r.qty_on_hand) <= 0 ? 'red' : 'orange.8'}>{qty(r.qty_on_hand)}</Text><Text size="xs" c="dimmed">min {qty(r.reorder_level)}</Text></Table.Td></Table.Tr>)}</Table.Tbody></Table>
              : <Text size="sm" c="dimmed">Everything is above its reorder level.</Text>}
            {!all && d.low_stock_count > 0 && <Button size="xs" variant="subtle" mt="xs" onClick={() => nav('/items')}>See all items</Button>}
          </Paper>
          <Paper withBorder radius="md" p="md" mb="md">
            <Text fw={600} mb="xs">Biggest customer balances</Text>
            <Table verticalSpacing={4} fz="sm"><Table.Tbody>{d.top_debtors.map((r: any, i: number) => <Table.Tr key={i}><Table.Td>{r.name}{all && <Text span size="xs" c="dimmed"> · {r.company}</Text>}</Table.Td><Table.Td className="num">{money(r.balance)}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
            <Button size="xs" variant="subtle" mt="xs" onClick={() => nav('/reports/ageing')}>Who owes us (ageing)</Button>
          </Paper>
          {!all && <Paper withBorder radius="md" p="md">
            <Text fw={600}>Open sales orders</Text><Text size="sm" c="dimmed">{d.open_sales_orders.n} waiting for delivery or invoice, worth {money(d.open_sales_orders.s)}</Text>
            <Button size="xs" variant="subtle" mt="xs" onClick={() => nav('/docs/SO')}>View orders</Button>
          </Paper>}
        </Grid.Col>
      </Grid>
    </>
  )
}
