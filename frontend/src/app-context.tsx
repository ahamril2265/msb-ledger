import { createContext, useContext, useEffect, useState, useCallback, type ReactNode } from 'react'
import { api, ApiError, session, PORTAL, type Me, type Company } from './api'

interface Ctx {
  me: Me | null | undefined        // undefined = still asking the server, null = nobody is signed in
  company: Company | null          // null = combined view
  companyId: string                // '' | id | 'ALL'
  setCompanyId: (id: string) => void
  can: (perm: string) => boolean
  reload: () => Promise<void>
  logout: () => void
  tick: number                     // changes every 20 s while the tab is visible (and on returning): views reload on it
  money: (v: any, opts?: { sign?: boolean; symbol?: boolean }) => string
}

const AppCtx = createContext<Ctx>(null as any)
export const useApp = () => useContext(AppCtx)

export function AppProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [companyId, setCid] = useState(session.company())
  const reload = useCallback(async () => {
    let m: Me | null
    try { m = await api<Me>('/me', { quiet: true }) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null)
      else setMe(x => x === undefined ? null : x)          // a network hiccup must not throw away what someone is typing
      return
    }
    setMe(m)
    if (m && m.companies.length && (!companyId || (companyId === 'ALL' ? m.companies.length < 2 : !m.companies.find(c => String(c.id) === companyId)))) {
      setCompanyId(String(m.companies[0].id))
    }
  }, [companyId])
  useEffect(() => { reload() }, [])
  // keep every open screen up to date without a manual refresh (polling: works the same on Vercel's serverless functions)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const bump = () => { if (document.visibilityState === 'visible') setTick(t => t + 1) }
    const timer = setInterval(bump, 20000)
    window.addEventListener('focus', bump); document.addEventListener('visibilitychange', bump)
    return () => { clearInterval(timer); window.removeEventListener('focus', bump); document.removeEventListener('visibilitychange', bump) }
  }, [])
  useEffect(() => { if (tick && me) reload() }, [tick])     // permissions, companies, a switched-off login
  const setCompanyId = (id: string) => { session.setCompany(id); setCid(id) }
  const company = me?.companies.find(c => String(c.id) === companyId) || null
  const can = (perm: string) => !!me && (me.permissions.includes('*') || me.permissions.includes(perm))
  const symbol = company?.currency_symbol ?? me?.companies[0]?.currency_symbol ?? ''
  const money = (v: any, o: { sign?: boolean; symbol?: boolean } = {}) => {
    const n = Number(v || 0)
    const s = Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    return `${n < 0 ? '−' : o.sign && n > 0 ? '+' : ''}${o.symbol === false ? '' : symbol + ' '}${s}`
  }
  const logout = async () => { await api('/logout', { method: 'POST' }); window.location.href = `/${PORTAL ?? 'admin'}/login` }
  return <AppCtx.Provider value={{ me, company, companyId, setCompanyId, can, reload, logout, money, tick }}>{children}</AppCtx.Provider>
}

export const DOC_NAMES: Record<string, string> = {
  QT: 'Quotation', SO: 'Sales Order', DO: 'Delivery Order', IV: 'Invoice', CS: 'Cash Sale', CN: 'Credit Note', DN: 'Debit Note',
  PO: 'Purchase Order', GR: 'Goods Received', PI: 'Purchase Invoice', OR: 'Customer Receipt', PV: 'Supplier Payment',
  JE: 'Journal Entry', TR: 'Bank Transfer', AJ: 'Stock Adjustment', OB: 'Opening Balance', TI: 'Stock In from Sister Company', ST: 'Stock Transfer',
}
export const CUSTOMER_DOCS = ['QT', 'SO', 'DO', 'IV', 'CS', 'CN', 'DN', 'OR']
export const SUPPLIER_DOCS = ['PO', 'GR', 'PI', 'PV']
export const qty = (v: any) => Number(v || 0).toLocaleString('en-US', { maximumFractionDigits: 2 })
export const today = () => new Date().toISOString().slice(0, 10)
export const fmtDate = (d: any) => d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : ''
