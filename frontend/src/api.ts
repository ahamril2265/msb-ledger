import { notifications } from '@mantine/notifications'

export type Role = 'admin' | 'bookkeeper' | 'sales' | 'store' | 'field_sales' | 'cashier'
export interface User { id: number; username: string; full_name: string; role: Role }
export interface Company { id: number; code: string; name: string; currency_symbol: string; locked_until: string | null; source_system: string | null; imported_at: string | null
  posting_method: 'real_time' | 'batch'; fiscal_year_start: number; first_period: string | null; cust_terms_days: number; cust_credit_limit: number; supp_terms_days: number }
export interface Me { user: User; permissions: string[]; sees_cost: boolean; companies: Company[]; pos_company_id: number | null }

/** Which page (portal) we're on: /admin, /sales or /pos. Each keeps its own sign-in, so they can run side by side. */
export type Portal = 'admin' | 'sales' | 'pos'
export const PORTAL: Portal | null = (['admin', 'sales', 'pos'] as const).find(p => window.location.pathname === '/' + p || window.location.pathname.startsWith('/' + p + '/')) ?? null
const TOKEN = 'msb.token.' + (PORTAL ?? 'none')
const COMPANY = 'msb.company.' + (PORTAL ?? 'none')

// the setup code typed on an empty system: kept in memory only, gone when the page closes
let setupCode = ''

export const session = {
  setSetupCode: (c: string) => { setupCode = c },
  token: () => localStorage.getItem(TOKEN),
  setToken: (t: string | null) => (t ? localStorage.setItem(TOKEN, t) : localStorage.removeItem(TOKEN)),
  company: () => localStorage.getItem(COMPANY) || '',
  setCompany: (c: string) => localStorage.setItem(COMPANY, c),
}

export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s } }

export async function api<T = any>(path: string, opts: { method?: string; body?: any; company?: string; quiet?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', 'X-Client': 'msb-2' }   // see clear_stale_copies in main.py
  const t = session.token()
  if (t) headers.Authorization = 'Bearer ' + t
  const c = opts.company ?? session.company()
  if (c) headers['X-Company'] = c
  if (setupCode && path.startsWith('/setup/')) headers['X-Setup-Code'] = setupCode
  const res = await fetch('/api' + path, { method: opts.method || (opts.body ? 'POST' : 'GET'), headers, body: opts.body ? JSON.stringify(opts.body) : undefined })
  // an expired sign-in sends you back to sign in; a wrong password typed into a form (sign-in, start screen) just shows its error
  if (res.status === 401 && path !== '/login' && !path.startsWith('/start/') && !path.startsWith('/setup/')) {
    session.setToken(null)
    window.location.href = `/${PORTAL ?? 'admin'}/login`
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const msg = typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map((d: any) => d.msg).join(', ') : 'Something went wrong.'
    if (!opts.quiet) notifications.show({ color: 'red', title: (opts.method || (opts.body ? 'POST' : 'GET')) === 'GET' ? 'Could not load' : 'Not saved', message: msg })
    throw new ApiError(msg, res.status)
  }
  return data
}

export const ok = (message: string) => notifications.show({ color: 'teal', message })
