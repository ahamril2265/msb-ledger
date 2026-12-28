import { notifications } from '@mantine/notifications'

export const MIN_PASSWORD = 12
export const PASSWORD_HINT = 'At least 12 characters. Three or four unrelated words work well.'

export type Role = 'admin' | 'bookkeeper' | 'sales' | 'store' | 'field_sales' | 'cashier'
export interface User { id: number; username: string; full_name: string; role: Role }
export interface Company { id: number; code: string; name: string; currency_symbol: string; locked_until: string | null; source_system: string | null; imported_at: string | null
  posting_method: 'real_time' | 'batch'; fiscal_year_start: number; first_period: string | null; cust_terms_days: number; cust_credit_limit: number; supp_terms_days: number }
export interface Me { user: User; permissions: string[]; sees_cost: boolean; companies: Company[]; pos_company_id: number | null
  password_change: boolean                                                 // signed in with a temporary or too weak password
  mfa: { on: boolean; setup_needed: boolean; codes_left: number } }          // two-step sign-in

/** Which page (portal) we're on: /admin, /sales or /pos. Each keeps its own sign-in, so they can run side by side. */
export type Portal = 'admin' | 'sales' | 'pos'
export const PORTAL: Portal | null = (['admin', 'sales', 'pos'] as const).find(p => window.location.pathname === '/' + p || window.location.pathname.startsWith('/' + p + '/')) ?? null
const COMPANY = 'msb.company.' + (PORTAL ?? 'none')

// the setup code typed before creating a company or loading one into an empty system: kept in memory only, gone when the page closes
let setupCode = ''

export const session = {
  setSetupCode: (c: string) => { setupCode = c },
  company: () => localStorage.getItem(COMPANY) || '',
  setCompany: (c: string) => localStorage.setItem(COMPANY, c),
}

// Sign-ins used to be kept here, readable by any script. They are HttpOnly cookies now; remove what older versions left behind.
for (const k of Object.keys(localStorage)) if (k.startsWith('msb.token.')) localStorage.removeItem(k)

export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s } }

type Opts = { method?: string; body?: any; company?: string }

/** One request to the server. The browser adds the sign-in cookie; X-Portal says which page's sign-in to use. */
function send(path: string, opts: Opts = {}) {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', 'X-Client': 'msb-2', 'X-Portal': PORTAL ?? 'admin' }   // see same_site_only in main.py
  const c = opts.company ?? session.company()
  if (c) headers['X-Company'] = c
  if (setupCode && (path.startsWith('/setup/') || path === '/start/create')) headers['X-Setup-Code'] = setupCode
  return fetch('/api' + path, { method: opts.method || (opts.body ? 'POST' : 'GET'), headers, credentials: 'same-origin', body: opts.body ? JSON.stringify(opts.body) : undefined })
}

// 428: the server wants to know it is really you before something that affects the whole system (see ConfirmHost)
let confirmer: (() => Promise<boolean>) | null = null
export const onConfirm = (f: (() => Promise<boolean>) | null) => { confirmer = f }
async function sendConfirmed(path: string, opts: Opts = {}) {
  const r = await send(path, opts)
  return r.status === 428 && confirmer && await confirmer() ? send(path, opts) : r
}

/** Fetch a file and save it under the name the server gives it. */
export async function download(path: string, fallbackName: string) {
  const r = await sendConfirmed(path)
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Could not create the file.')
  const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || fallbackName
  const url = URL.createObjectURL(await r.blob()); const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url)
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; company?: string; quiet?: boolean } = {}): Promise<T> {
  const res = await sendConfirmed(path, opts)
  // an expired sign-in sends you back to sign in; a wrong password typed into a form (sign-in, start screen) just shows its error
  if (res.status === 401 && path !== '/login' && path !== '/me' && !path.startsWith('/start/') && !path.startsWith('/setup/')) {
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
