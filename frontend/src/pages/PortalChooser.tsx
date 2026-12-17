import { Anchor, Box, Center, Paper, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import ThemeToggle from '../components/ThemeToggle'
import { IconBuildingStore, IconDeviceMobile, IconCash } from '@tabler/icons-react'

const PAGES = [
  { href: '/admin', icon: IconBuildingStore, title: 'Office', who: 'Owner, bookkeeper, counter sales, storekeeper', what: 'Sales documents, stock, accounting, reports, order approvals' },
  { href: '/sales', icon: IconDeviceMobile, title: 'Field sales', who: 'Field salespeople (phone)', what: 'Check stock and prices, submit orders, follow approval' },
  { href: '/pos', icon: IconCash, title: 'POS till', who: 'Cashiers', what: 'Scan, take payment, print receipt' },
]

export default function PortalChooser() {
  return (
    <><Box pos="fixed" top={12} right={12}><ThemeToggle /></Box>
    <Center mih="100vh" p="md">
      <Stack maw={900} w="100%">
        <div><Title order={2} c="var(--mantine-color-blue-text)">MSB Ledger</Title><Text c="dimmed">Choose your page. Each one has its own sign-in; bookmark yours.</Text></div>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          {PAGES.map(p => (
            <Anchor key={p.href} href={p.href} underline="never" c="inherit">
              <Paper withBorder radius="lg" p="lg" h="100%" className="clickable">
                <ThemeIcon size={44} radius="md" mb="sm"><p.icon size={26} /></ThemeIcon>
                <Text fw={700} size="lg">{p.title}</Text>
                <Text size="sm" c="blue" mb={6}>{window.location.host}{p.href}</Text>
                <Text size="sm">{p.what}</Text>
                <Text size="xs" c="dimmed" mt={6}>For: {p.who}</Text>
              </Paper>
            </Anchor>
          ))}
        </SimpleGrid>
      </Stack>
    </Center></>
  )
}
