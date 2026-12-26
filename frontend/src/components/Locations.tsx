import { useEffect, useState } from 'react'
import { Select, Text, type SelectProps } from '@mantine/core'
import { api } from '../api'
import { useApp, qty as fq } from '../app-context'
import { SEARCH_PROPS } from './Pickers'

export interface Loc { id: number; name: string; active: boolean; is_default: boolean; is_till: boolean; items: number; used: boolean }

/** The company's stock locations (null until loaded). With only one, screens leave locations out altogether. */
export function useLocations() {
  const { companyId, tick, can } = useApp(); const [all, setAll] = useState<Loc[] | null>(null)
  const load = () => api('/stock-locations', { quiet: true }).then(setAll).catch(() => setAll([]))
  useEffect(() => { if (companyId && companyId !== 'ALL' && can('stock_view')) load(); else setAll([]) }, [companyId, tick])
  const active = (all || []).filter(l => l.active)
  return { all: all || [], loaded: all !== null, active, many: active.length > 1, def: active.find(l => l.is_default) || null, reload: load }
}

/** How much of an item is at one place (every item from the server lists the places it is kept at). */
export const stockAt = (item: any, locationId: number | null | undefined) => Number((item?.locations || []).find((l: any) => l.id === locationId)?.qty || 0)

export function LocationSelect({ list, value, onChange, ...rest }: { list: Loc[]; value: number | null; onChange: (id: number | null) => void } & Omit<SelectProps, "data" | "value" | "onChange" | "list">) {
  return <Select {...SEARCH_PROPS} allowDeselect={false} placeholder="Choose a location" {...rest} data={list.map(l => ({ value: String(l.id), label: l.name }))}
    value={value ? String(value) : null} onChange={v => onChange(v ? Number(v) : null)} />
}

/** "Main 120 · Shop 24": shown only when an item is somewhere other than one single place. */
export function Places({ item, always }: { item: any; always?: boolean }) {
  const l = item?.locations || []
  if (!l.length || (l.length === 1 && !always)) return null
  return <Text size="xs" c="dimmed">{l.map((x: any) => `${x.name} ${fq(x.qty)}`).join(' · ')}</Text>
}
