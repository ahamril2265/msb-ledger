import { useCallback, useEffect, useState } from 'react'
import { api, session } from '../api'
import { useApp, DOC_NAMES } from '../app-context'
import { kindLabel, standard, type Design, type Letterhead, type PrintSetup } from './types'

export const PLAIN: Letterhead = { logo: null, logo_height: 16, align: 'left', tagline: '', show_address: true, show_reg_no: true, show_tax_no: false, show_phone: true, show_email: true, show_website: false, footer: '',
  receipt_logo: true, receipt_message: 'Thank you! Please come again.' }
const kept = new Map<string, PrintSetup>()

/** Letterhead and templates of a company. The last known ones are used at once while the current ones load, so printing never waits. */
export function usePrintSetup(company?: string) {
  const { me } = useApp(); const id = company || session.company(); const [, redraw] = useState(0); const [failed, setFailed] = useState(false)
  const load = useCallback(async () => {
    if (!id || id === 'ALL') return
    try { kept.set(id, await api<PrintSetup>('/print/setup', { company: id, quiet: true })); setFailed(false) } catch { setFailed(true) }
    redraw(n => n + 1)
  }, [id])
  useEffect(() => { load() }, [load])
  const co = me?.companies.find(c => String(c.id) === id)
  const plain: PrintSetup = { company: { name: id === 'ALL' ? 'All companies combined' : co?.name ?? '', currency_symbol: co?.currency_symbol ?? me?.companies[0]?.currency_symbol ?? '' }, letterhead: PLAIN, templates: [], can_edit: false }
  const setup = kept.get(id) ?? (id === 'ALL' || failed ? kept.get(id + ':plain') ?? (kept.set(id + ':plain', plain), plain) : null)          // without a connection the standard look still prints
  return { setup, load }
}
/** The look something prints with: the picked template, else the company's default, else Standard. */
export function designFor(setup: PrintSetup, kind: string, id: string | null): { id: string; design: Design } {
  const mine = setup.templates.filter(t => t.kind === kind); const t = id === '0' ? undefined : mine.find(x => String(x.id) === id) ?? mine.find(x => x.is_default)
  return t ? { id: String(t.id), design: { ...standard(kind), ...t.design } } : { id: '0', design: standard(kind) }
}
export const defaultTitle = (kind: string) => kind === 'RECEIPT' ? 'Cash sale' : DOC_NAMES[kind] ?? kindLabel(kind)

/** Prints what is in the print area, with a sensible name if it is saved as a PDF. */
export function printPages(name: string) {
  const old = document.title; document.title = name.replace(/[\\/:*?"<>|]+/g, '-')
  window.addEventListener('afterprint', () => { document.title = old }, { once: true })
  window.print()
}
