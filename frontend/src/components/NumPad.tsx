import { Button, SimpleGrid } from '@mantine/core'
import { IconBackspace } from '@tabler/icons-react'

/** Big on-screen number keys for touch screens, so the tablet's own keyboard never has to pop up.
 *  Works on a string value (so "12." can be typed on the way to "12.5"). */
export default function NumPad({ value, onChange, onEnter, decimals = true, enterLabel = 'OK', size = 64 }:
  { value: string; onChange: (v: string) => void; onEnter?: () => void; decimals?: boolean; enterLabel?: string; size?: number }) {
  const press = (k: string) => {
    if (k === 'back') return onChange(value.slice(0, -1))
    if (k === 'clear') return onChange('')
    if (k === '.') { if (!decimals || value.includes('.')) return; return onChange((value || '0') + '.') }
    const next = value === '0' ? k : value + k
    const [, frac] = next.split('.')
    if (frac && frac.length > 2) return                       // money and quantities: at most 2 decimals here
    if (next.replace('.', '').length > 9) return              // no absurd numbers from a stuck finger
    onChange(next)
  }
  const key = (k: string, label: any = k, extra: any = {}) => (
    <Button key={k} h={size} variant="default" fz={22} fw={700} onClick={() => press(k)} aria-label={typeof label === 'string' ? `Key ${label}` : k} {...extra}>{label}</Button>
  )
  return (
    <SimpleGrid cols={onEnter ? 4 : 3} spacing={6}>
      {key('7')}{key('8')}{key('9')}{onEnter && key('back', <IconBackspace size={24} />, { 'aria-label': 'Delete last digit' })}
      {key('4')}{key('5')}{key('6')}{onEnter && key('clear', 'C', { color: 'red', 'aria-label': 'Clear' })}
      {key('1')}{key('2')}{key('3')}{onEnter && <Button h={size * 2 + 6} style={{ gridRow: 'span 2' }} color="teal" fz={20} fw={800} onClick={onEnter}>{enterLabel}</Button>}
      {/* last row: with an OK key (4 columns) it is "0 0 . OK"; without (3 columns) "0 . delete" */}
      {key('0', '0', { style: { gridColumn: `span ${(onEnter ? 2 : 1) + (decimals ? 0 : 1)}` } })}{decimals && key('.', '.', { 'aria-label': 'Decimal point' })}
      {!onEnter && key('back', <IconBackspace size={24} />, { 'aria-label': 'Delete last digit' })}
    </SimpleGrid>
  )
}
