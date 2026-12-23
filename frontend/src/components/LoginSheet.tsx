import { Alert, Button, Group, Stack, Table, Text } from '@mantine/core'
import { IconCopy } from '@tabler/icons-react'
import { ok } from '../api'

export interface NewLogin { username: string; role: string; page: string; password: string }

/** Generated logins, shown once: the server keeps only a hash, so they can't be looked up again. */
export default function LoginSheet({ logins }: { logins: NewLogin[] }) {
  const copy = () => navigator.clipboard.writeText(logins.map(l => `${l.page}\t${l.username}\t${l.password}\t${l.role}`).join('\n')).then(() => ok('Logins copied'))
  return (
    <Stack gap="xs">
      <Alert color="orange" variant="light">Write {logins.length > 1 ? 'these' : 'this'} down or copy now: <b>not shown again</b>. Each password works for 24 hours, and at their first sign-in the person chooses their own. If it runs out, give them a new one under Users & logins.</Alert>
      <Table verticalSpacing={4}>
        <Table.Thead><Table.Tr><Table.Th>Username</Table.Th><Table.Th>Password</Table.Th><Table.Th>Role</Table.Th><Table.Th>Signs in at</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{logins.map(l => <Table.Tr key={l.username}><Table.Td fw={600}>{l.username}</Table.Td><Table.Td><Text ff="monospace" size="sm" style={{ whiteSpace: 'nowrap' }}>{l.password}</Text></Table.Td>
          <Table.Td>{l.role}</Table.Td><Table.Td>{l.page}</Table.Td></Table.Tr>)}</Table.Tbody>
      </Table>
      <Group><Button variant="light" size="xs" leftSection={<IconCopy size={14} />} onClick={copy}>Copy all</Button></Group>
    </Stack>
  )
}
