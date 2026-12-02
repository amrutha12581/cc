import { useEffect, useState, type ReactNode } from 'react'
import { fetchBlobUrl } from './api'

export const label = (s: string) => s.toLowerCase().split('_').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')

export function fmt(iso?: string | null) {
  if (!iso) return '-'
  const fixed = /[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`
  return new Date(fixed).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
}

export const inputCls = 'mt-1 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100'
export const btnPrimary = 'rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-800 disabled:cursor-wait disabled:opacity-60'
export const btnGhost = 'rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60'
export const btnDanger = 'rounded-lg border border-red-300 px-4 py-2.5 text-sm font-semibold text-red-700 hover:bg-red-50 disabled:opacity-60'

const COLORS: Record<string, string> = {
  PENDING: 'bg-amber-100 text-amber-800', IN_PROGRESS: 'bg-blue-100 text-blue-800', RESOLVED: 'bg-green-100 text-green-800',
  LOW: 'bg-slate-100 text-slate-700', MEDIUM: 'bg-sky-100 text-sky-800', HIGH: 'bg-orange-100 text-orange-800', CRITICAL: 'bg-red-100 text-red-800',
  WITHDRAWN: 'bg-slate-200 text-slate-600', WARN: 'bg-purple-100 text-purple-800',
}
export function Badge({ value, text }: { value: string; text?: string }) {
  return <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ${COLORS[value] ?? 'bg-slate-100 text-slate-700'}`}>{text ?? label(value)}</span>
}

export const Card = ({ children, className = '' }: { children: ReactNode; className?: string }) => (
  <section className={`rounded-2xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</section>
)
export const Alert = ({ kind = 'error', children }: { kind?: 'error' | 'ok'; children: ReactNode }) => (
  <p role={kind === 'error' ? 'alert' : 'status'} className={`rounded-lg px-3 py-2 text-sm ${kind === 'error' ? 'bg-red-50 text-red-700' : 'bg-green-50 text-green-700'}`}>{children}</p>
)
export const Field = ({ name, children, hint }: { name: string; children: ReactNode; hint?: string }) => (
  <label className="block text-sm font-medium text-slate-700">{name}{children}{hint && <span className="mt-1 block text-xs font-normal text-slate-500">{hint}</span>}</label>
)
export const Loading = () => <p className="py-10 text-center text-sm text-slate-500">Loading...</p>
export const PageTitle = ({ children, right }: { children: ReactNode; right?: ReactNode }) => (
  <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><h1 className="text-2xl font-bold text-slate-900">{children}</h1>{right}</div>
)

/** Attachments are protected, so images are fetched with the auth header and shown from a blob URL. */
export function AuthImage({ url, name }: { url: string; name: string }) {
  const [src, setSrc] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let alive = true
    let made = ''
    fetchBlobUrl(url).then((u) => { made = u; if (alive) setSrc(u) }).catch(() => alive && setFailed(true))
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [url])
  if (failed) return <div className="grid h-28 w-28 place-items-center rounded-lg bg-slate-100 text-xs text-slate-500">Unavailable</div>
  if (!src) return <div className="h-28 w-28 animate-pulse rounded-lg bg-slate-100" />
  return <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={name} className="h-28 w-28 rounded-lg border border-slate-200 object-cover" /></a>
}

export const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export function checkImages(files: File[], alreadyHave = 0): string {
  if (alreadyHave + files.length > 3) return 'A complaint can have at most 3 images.'
  for (const f of files) {
    if (!IMAGE_TYPES.includes(f.type)) return `${f.name}: only JPG, PNG or WebP images are allowed.`
    if (f.size > 5 * 1024 * 1024) return `${f.name}: each image must be 5 MB or smaller.`
  }
  return ''
}
