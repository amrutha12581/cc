const KEY = 'campuscare_token'
let token = sessionStorage.getItem(KEY) ?? ''
let unauthorized: () => void = () => {}

export function setToken(value: string) {
  token = value
  if (value) sessionStorage.setItem(KEY, value)
  else sessionStorage.removeItem(KEY)
}
export const hasToken = () => token !== ''
export function onUnauthorized(fn: () => void) { unauthorized = fn }

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export const errText = (e: unknown, fallback = 'Something went wrong. Please try again.') => (e instanceof Error ? e.message : fallback)

function detailText(body: unknown): string {
  const d = (body as { detail?: unknown } | null)?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) {
    const text = d.map((x) => (typeof x?.msg === 'string' ? x.msg : '')).filter(Boolean).join('; ')
    return text || 'Please check the form and try again.'
  }
  return 'The request could not be completed. Please try again.'
}

type Query = Record<string, string | number | boolean | undefined | null>
type Opts = { method?: string; json?: unknown; form?: FormData; query?: Query }

function qs(query?: Query) {
  if (!query) return ''
  const p = new URLSearchParams()
  Object.entries(query).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') p.set(k, String(v)) })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.json)
  }
  const res = await fetch(path + qs(opts.query), { method: opts.method ?? (body ? 'POST' : 'GET'), headers, body })
  if (!res.ok) {
    if (res.status === 401 && token && !path.startsWith('/api/auth/')) unauthorized()
    throw new ApiError(detailText(await res.json().catch(() => null)), res.status)
  }
  if (res.status === 204) return undefined as T
  return (await res.json().catch(() => undefined)) as T
}

/** Fetch a protected file (attachments need the auth header) and return a temporary object URL. */
export async function fetchBlobUrl(path: string): Promise<string> {
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError('Image could not be loaded.', res.status)
  return URL.createObjectURL(await res.blob())
}

export const countOf = (o: Record<string, number> | undefined) => (o ? (o.count ?? o.unread_count ?? Object.values(o)[0] ?? 0) : 0)
