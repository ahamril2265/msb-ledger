import { useEffect, useState } from 'react'
import { Select, type SelectProps, type ComboboxItem, type OptionsFilter } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { api } from '../api'
import { useApp } from '../app-context'

type P = Omit<SelectProps, 'data' | 'onChange' | 'value'> & { value: number | null; onChange: (id: number | null, row?: any) => void }

/** Shared behaviour for every dropdown: type to search, Enter picks the top match. */
export const SEARCH_PROPS = { searchable: true, selectFirstOptionOnChange: true, nothingFoundMessage: 'No match' } as const

/** Client-side filter: an exact code match first, then codes starting with the text, then anything containing it. */
export const codeFirstFilter: OptionsFilter = ({ options, search }) => {
  const q = search.trim().toLowerCase()
  if (!q) return options
  const items = options as ComboboxItem[]
  const code = (o: ComboboxItem) => o.label.split(' · ')[0].toLowerCase()
  const rank = (o: ComboboxItem) => code(o) === q ? 0 : code(o).startsWith(q) ? 1 : o.label.toLowerCase().includes(q) ? 2 : 9
  return items.filter(o => rank(o) < 9).sort((a, b) => rank(a) - rank(b))
}

function RemoteSelect({ path, toText: toLabel, value, onChange, initial, ...rest }: P & { path: string; toText: (r: any) => string; initial?: any }) {
  const { companyId } = useApp()
  const [q, setQ] = useState(''); const [dq] = useDebouncedValue(q, 200)
  const [rows, setRows] = useState<any[]>(initial ? [initial] : [])
  useEffect(() => {
    // the server already searches code, name and barcode and puts exact code matches first
    api(`${path}${path.includes('?') ? '&' : '?'}q=${encodeURIComponent(dq)}`, { quiet: true }).then(r => setRows(prev => {
      const keep = prev.filter(p => p.id === value); const ids = new Set(r.map((x: any) => x.id))
      return [...keep.filter(k => !ids.has(k.id)), ...r]
    })).catch(() => {})
  }, [dq, companyId])
  useEffect(() => { if (initial && !rows.find(r => r.id === initial.id)) setRows(r => [initial, ...r]) }, [initial?.id])
  return (
    <Select {...SEARCH_PROPS} clearable {...rest} filter={({ options }) => options} onSearchChange={setQ}
      data={rows.map(r => ({ value: String(r.id), label: toLabel(r) }))} value={value ? String(value) : null}
      onChange={v => onChange(v ? Number(v) : null, rows.find(r => String(r.id) === v))} />
  )
}

export const CustomerSelect = (p: P & { initial?: any }) => <RemoteSelect path="/customers" toText={r => `${r.code} · ${r.name}`} placeholder="Type customer code or name" {...p} />
export const SupplierSelect = (p: P & { initial?: any }) => <RemoteSelect path="/suppliers" toText={r => `${r.code} · ${r.name}`} placeholder="Type supplier code or name" {...p} />
export const ItemSelect = (p: P & { initial?: any }) => <RemoteSelect path="/items" toText={r => `${r.code} · ${r.description}`} placeholder="Type item code, name or barcode" {...p} />

export function AccountSelect({ value, onChange, accountFilter: filter, ...rest }: P & { accountFilter?: (a: any) => boolean }) {
  const [rows, setRows] = useState<any[]>([])
  const { companyId } = useApp()
  useEffect(() => { api('/accounts', { quiet: true }).then(setRows).catch(() => {}) }, [companyId])
  const list = filter ? rows.filter(filter) : rows
  return <Select {...SEARCH_PROPS} filter={codeFirstFilter} placeholder="Type account code or name" {...rest}
    data={list.map(a => ({ value: String(a.id), label: `${a.code} · ${a.name}` }))}
    value={value ? String(value) : null} onChange={v => onChange(v ? Number(v) : null, rows.find(a => String(a.id) === v))} />
}

export const isBankOrCash = (a: any) => a.special === 'BANK' || a.special === 'CASH'
