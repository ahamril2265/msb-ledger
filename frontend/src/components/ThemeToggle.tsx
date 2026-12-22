import { ActionIcon, Tooltip, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { IconMoon, IconSun } from '@tabler/icons-react'

/** Light / dark switch. The choice is remembered in this browser (all three pages share it). */
export default function ThemeToggle({ variant = 'default', size = 'lg', color }: { variant?: string; size?: string; color?: string }) {
  const { setColorScheme } = useMantineColorScheme()
  const scheme = useComputedColorScheme('light', { getInitialValueInEffect: false })
  const next = scheme === 'dark' ? 'light' : 'dark'
  return (
    <Tooltip label={`Switch to ${next} theme`}>
      <ActionIcon variant={variant} size={size} color={color} radius="md" aria-label={`Switch to ${next} theme`} onClick={() => setColorScheme(next)} className="no-print">
        {scheme === 'dark' ? <IconSun size={18} /> : <IconMoon size={18} />}
      </ActionIcon>
    </Tooltip>
  )
}
